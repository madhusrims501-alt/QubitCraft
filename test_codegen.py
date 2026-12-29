"""Tests for the multi-language code generators (C, C++, Java, Python/Qiskit).

Every generator consumes the same IR. Tests check (1) the IR, (2) that each generated file contains exactly the IR's
operations in the same order, and (3) by really compiling/running the generated programs, that all four produce the
behaviour of the same circuit. Oracles: an independent numpy simulator (exact outcome distributions) and
qiskit.quantum_info.Statevector built by the existing mapper.build_circuit (exact statevectors).
Tests that need a compiler (gcc, g++, javac) are skipped if it is not installed; Python tests always run.
"""
import os, re, shutil, subprocess, sys, tempfile, unittest
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
from lexer import QubitCraftError
from codegen import build_ir, generate_code
from generators import generate_all
from mapper import build_circuit
from app import app
from qiskit.quantum_info import Statevector

BELL = "qubit q0\nqubit q1\nH q0\nCX q0, q1\nMEASURE q0\nMEASURE q1"
DETERMINISTIC = "qubit a\nqubit b\nqubit c\nX a\nCX a, b\nMEASURE a\nMEASURE b\nMEASURE c"
MID_CIRCUIT = "qubit q0\nH q0\nMEASURE q0\nH q0\nMEASURE q0"
NO_MEASURE = "qubit q0\nqubit q1\nqubit q2\nH q0\nCX q0, q1\nY q2\nH q2\nZ q1\nCX q2, q0\nX q1"
CANCEL = "qubit q0\nqubit q1\nH q0\nX q0\nX q0\nH q0\nCX q0, q1\nCX q0, q1\nZ q1\nH q1\nMEASURE q1"
ROUTING = "qubit q0\nqubit q1\nqubit q2\nH q0\nCX q0, q2\nMEASURE q0\nMEASURE q1\nMEASURE q2"
SHOTS, SEED = 20000, 123
GATE_RE = {   # regex recovering (gate, qubits, cbit) from each generated language
    "c": re.compile(r"^\s*(?:apply_(h|x|y|z|cx|swap)\(([\d, ]+)\);|measure_qubit\((\d+), (\d+), &clbits\);)$", re.M),
    "cpp": re.compile(r"^\s*sim\.(h|x|y|z|cx|swap_qubits)\(([\d, ]+)\);|^\s*sim\.measure\((\d+), (\d+), clbits\);", re.M),
    "java": re.compile(r"^\s*sim\.(h|x|y|z|cx|swap)\(([\d, ]+)\);|^\s*clbits = sim\.measure\((\d+), (\d+), clbits\);", re.M),
    "python": re.compile(r"^\s*qc\.(h|x|y|z|cx|swap)\(([\d, ]+)\)$|^\s*qc\.measure\((\d+), (\d+)\)$", re.M),
}


def recovered_ops(key, code):
    out = []
    for m in GATE_RE[key].finditer(code):
        if m.group(1):
            out.append((m.group(1).replace("_qubits", "").upper(), tuple(int(x) for x in m.group(2).split(",")), None))
        else:
            out.append(("MEASURE", (int(m.group(3)),), int(m.group(4))))
    return out


def ir_ops(ir):
    return [(o.gate, o.qubits, o.cbit) for o in ir.ops]


# ---------- independent reference simulators ----------
def reference_distribution(ir):
    """Exact classical-register distribution by branching on every measurement (numpy only, no Qiskit)."""
    n, m = ir.num_qubits, ir.num_clbits
    H = np.array([[1, 1], [1, -1]]) / np.sqrt(2)
    single = {"H": H, "X": np.array([[0, 1], [1, 0]]), "Y": np.array([[0, -1j], [1j, 0]]), "Z": np.diag([1, -1])}
    result = {}

    def apply1(psi, M, q):
        psi = psi.reshape([2] * n)               # axis n-1-q holds qubit q
        ax = n - 1 - q
        return np.moveaxis(np.tensordot(M, psi, axes=([1], [ax])), 0, ax).reshape(-1)

    def run(i, psi, bits, p):
        while i < len(ir.ops):
            o = ir.ops[i]
            if o.gate in single:
                psi = apply1(psi, single[o.gate], o.qubits[0])
            elif o.gate in ("CX", "SWAP"):
                new = psi.copy()
                for s in range(1 << n):
                    a, b = o.qubits
                    if o.gate == "CX" and (s >> a) & 1:
                        new[s ^ (1 << b)] = psi[s]
                    elif o.gate == "CX":
                        new[s] = psi[s]
                    else:
                        t = s if ((s >> a) & 1) == ((s >> b) & 1) else s ^ (1 << a) ^ (1 << b)
                        new[t] = psi[s]
                psi = new
            else:
                q = o.qubits[0]
                for outcome in (0, 1):
                    mask = np.array([((s >> q) & 1) == outcome for s in range(1 << n)])
                    prob = float(np.sum(np.abs(psi[mask]) ** 2))
                    if prob > 1e-12:
                        run(i + 1, np.where(mask, psi, 0) / np.sqrt(prob), bits | (outcome << o.cbit), p * prob)
                return
            i += 1
        key = format(bits, f"0{m}b")
        result[key] = result.get(key, 0.0) + p

    psi0 = np.zeros(1 << n, dtype=complex)
    psi0[0] = 1
    run(0, psi0, 0, 1.0)
    return result


def parse_output(text):
    lines = text.strip().splitlines()
    assert lines[0] == "QubitCraft result", text
    info, rows, i = {}, [], 1
    while i < len(lines) and not lines[i].endswith(":"):
        k, v = lines[i].split("=")
        info[k] = v
        i += 1
    for line in lines[i + 1:]:
        rows.append(line.split())
    return info, rows


def counts_of(text):
    info, rows = parse_output(text)
    assert info["mode"] == "counts"
    return {r[0]: int(r[1]) for r in rows}


def state_of(text):
    info, rows = parse_output(text)
    assert info["mode"] == "statevector"
    return {r[0]: complex(float(r[1]), float(r[2])) for r in rows}


def tvd(counts, dist):
    total = sum(counts.values())
    return 0.5 * sum(abs(counts.get(k, 0) / total - dist.get(k, 0.0)) for k in set(counts) | set(dist))


def qiskit_state(src_ir, n):
    qubits = src_ir.qubit_names
    ops = [{"gate": o.gate, "qubits": [qubits[q] for q in o.qubits]} for o in src_ir.ops]
    sv = Statevector.from_instruction(build_circuit(qubits, ops, measure=False))
    return {format(i, f"0{n}b"): a for i, a in enumerate(sv.data) if abs(a) ** 2 > 1e-12}


# ---------- building and running generated programs ----------
GCC, GPP, JAVAC, JAVA = (shutil.which(x) for x in ("gcc", "g++", "javac", "java"))
EXE = ".exe" if os.name == "nt" else ""


class Built:
    """Writes the generated files of one program into a temp dir and compiles whatever toolchains exist."""
    def __init__(self, src, stage="original"):
        self.ir = build_ir(src, stage, "linear", 5, SHOTS, SEED)
        self.out = generate_all(self.ir)
        self.dir = tempfile.mkdtemp(prefix="qcgen_")
        for o in self.out.values():
            with open(os.path.join(self.dir, o["filename"]), "w", encoding="utf-8", newline="\n") as f:
                f.write(o["code"])
        self.cmd = {"python": [sys.executable, os.path.join(self.dir, "qubitcraft_program.py")]}
        if GCC:
            self._ok([GCC, "-std=c99", "-O2", "-Wall", "-Wextra", "-pedantic", "-Werror", "-ffp-contract=off", "-o",
                      "c_prog" + EXE, "qubitcraft_program.c", "-lm"])
            self.cmd["c"] = [os.path.join(self.dir, "c_prog" + EXE)]
        if GPP:
            self._ok([GPP, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pedantic", "-Werror", "-ffp-contract=off", "-o",
                      "cpp_prog" + EXE, "qubitcraft_program.cpp"])
            self.cmd["cpp"] = [os.path.join(self.dir, "cpp_prog" + EXE)]
        if JAVAC and JAVA:
            self._ok([JAVAC, "-Xlint:all", "-Werror", "QubitCraftProgram.java"])
            self.cmd["java"] = [JAVA, "-cp", self.dir, "QubitCraftProgram"]

    def _ok(self, cmd):
        p = subprocess.run(cmd, cwd=self.dir, capture_output=True, text=True)
        assert p.returncode == 0, f"compile failed: {' '.join(cmd)}\n{p.stdout}{p.stderr}"

    def run(self, key, *args):
        p = subprocess.run(self.cmd[key] + [str(a) for a in args], capture_output=True, text=True, timeout=120)
        self.last_returncode = p.returncode
        assert p.returncode == 0, p.stderr
        return p.stdout


_cache = {}
def built(src, stage="original"):
    if (src, stage) not in _cache:
        _cache[(src, stage)] = Built(src, stage)
    return _cache[(src, stage)]


class TestIR(unittest.TestCase):
    def test_original_ir_preserves_order_and_semantics(self):
        ir = build_ir(BELL)
        self.assertEqual(ir_ops(ir), [("H", (0,), None), ("CX", (0, 1), None), ("MEASURE", (0,), 0), ("MEASURE", (1,), 1)])
        self.assertEqual((ir.num_qubits, ir.num_clbits), (2, 2))
        self.assertEqual([o.line for o in ir.ops], [3, 4, 5, 6])

    def test_measure_bits_follow_program_order(self):
        ir = build_ir("qubit a\nqubit b\nMEASURE b\nMEASURE a\nMEASURE b")
        self.assertEqual([(o.qubits[0], o.cbit) for o in ir.ops], [(1, 0), (0, 1), (1, 2)])

    def test_optimized_and_mapped_stages(self):
        self.assertEqual(len(build_ir(CANCEL, "original").ops), 9)
        self.assertEqual(ir_ops(build_ir(CANCEL, "optimized")), [("Z", (1,), None), ("H", (1,), None), ("MEASURE", (1,), 0)])
        mapped = build_ir(ROUTING, "mapped", "linear", 3)
        self.assertEqual(mapped.num_qubits, 3)
        self.assertIn("SWAP", [o.gate for o in mapped.ops])
        self.assertEqual(mapped.num_clbits, 3)

    def test_errors(self):
        for src, phase in [("qubit q0\nFOO q0", "lexical"), ("qubit q0\nH q1", "syntax"), ("", "syntax"), ("H q0", "syntax")]:
            with self.assertRaises(QubitCraftError) as c:
                generate_code(src)
            self.assertEqual(c.exception.phase, phase)
        with self.assertRaises(QubitCraftError) as c:      # too many qubits for a dense simulator: explained, not approximated
            build_ir("\n".join(f"qubit q{i}" for i in range(21)))
        self.assertEqual(c.exception.phase, "codegen")
        with self.assertRaises(QubitCraftError):
            build_ir(BELL, "bogus")
        with self.assertRaises(QubitCraftError):           # mapper limits still apply
            build_ir(BELL, "mapped", "linear", 1)
        with self.assertRaises(QubitCraftError):
            build_ir("qubit a\n" + "MEASURE a\n" * 64)


class TestGeneratedText(unittest.TestCase):
    """Each generator must contain exactly the IR's operations, in order (no toolchain needed)."""
    def test_same_ops_in_every_language(self):
        for src, stage in [(BELL, "original"), (NO_MEASURE, "original"), (CANCEL, "optimized"), (ROUTING, "mapped"), (MID_CIRCUIT, "original")]:
            ir = build_ir(src, stage, "linear", 3 if stage == "mapped" else 5)
            outs = generate_all(ir)
            self.assertEqual(list(outs), ["c", "cpp", "java", "python"])
            for key, o in outs.items():
                with self.subTest(stage=stage, lang=key):
                    self.assertEqual(recovered_ops(key, o["code"]), ir_ops(ir))

    def test_metadata_and_constants(self):
        ir = build_ir(BELL)
        o = generate_all(ir)
        self.assertEqual([o[k]["filename"] for k in o], ["qubitcraft_program.c", "qubitcraft_program.cpp", "QubitCraftProgram.java", "qubitcraft_program.py"])
        self.assertIn("#define NUM_QUBITS 2", o["c"]["code"])
        self.assertIn("constexpr unsigned NUM_CBITS = 2;", o["cpp"]["code"])
        self.assertIn("static final int NUM_QUBITS = 2;", o["java"]["code"])
        self.assertIn("QuantumCircuit(NUM_QUBITS, NUM_CBITS)", o["python"]["code"])
        for x in o.values():
            self.assertTrue(x["build"] and x["run"] and x["code"].strip())

    def test_python_output_is_valid_python(self):
        for src in (BELL, NO_MEASURE, MID_CIRCUIT):
            compile(generate_all(build_ir(src))["python"]["code"], "gen.py", "exec")


class TestAPI(unittest.TestCase):
    def setUp(self):
        self.c = app.test_client()

    def test_generate(self):
        r = self.c.post("/api/generate", json={"code": BELL})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json["outputs"]), {"c", "cpp", "java", "python"})
        self.assertEqual(r.json["ir"]["num_qubits"], 2)
        self.assertTrue(r.json["limitations"])
        r = self.c.post("/api/generate", json={"code": ROUTING, "stage": "mapped", "topology": "linear", "num_physical": 3})
        self.assertIn("swap", r.json["outputs"]["c"]["code"])

    def test_generate_errors_are_clear(self):
        r = self.c.post("/api/generate", json={"code": "qubit q0\nH q1"})
        self.assertEqual((r.status_code, r.json["error"]["phase"], r.json["error"]["line"]), (400, "syntax", 2))
        self.assertIn("declared", r.json["error"]["message"])
        for body in [{"code": 5}, {"code": BELL, "shots": 0}, {"code": BELL, "seed": -1}, {"code": BELL, "num_physical": 99},
                     {"code": BELL, "stage": "x"}, {"code": BELL, "shots": True}]:
            self.assertEqual(self.c.post("/api/generate", json=body).status_code, 400, body)
        self.assertEqual(self.c.post("/api/generate", data="x").status_code, 400)

    def test_existing_endpoints_still_work(self):
        self.assertEqual(self.c.get("/api/health").json["status"], "ok")
        self.assertEqual(self.c.post("/api/compile", json={"code": BELL, "topology": "linear", "num_physical": 5}).status_code, 200)
        for f in ("/", "/codegen.js", "/style.css", "/app.js"):
            self.assertEqual(self.c.get(f).status_code, 200, f)


class TestExecution(unittest.TestCase):
    """Compile/run the generated programs for real and compare them with independent oracles."""
    def langs(self, b):
        return list(b.cmd)

    def test_toolchains_compiled(self):
        b = built(BELL)
        self.assertIn("python", b.cmd)
        for tool, key in [(GCC, "c"), (GPP, "cpp"), (JAVAC and JAVA, "java")]:
            if not tool:
                print(f"  [skipped: toolchain for {key} not installed]")

    def test_deterministic_circuit_identical_everywhere(self):
        b = built(DETERMINISTIC)
        # X a; CX a,b -> a=1,b=1,c=0 ; classical bits c0=a, c1=b, c2=c -> bitstring (c2 c1 c0) = "011"
        for key in self.langs(b):
            self.assertEqual(counts_of(b.run(key, 500, 1)), {"011": 500}, key)

    def test_bell_all_languages_match_reference(self):
        b = built(BELL)
        ref = reference_distribution(b.ir)
        self.assertEqual(set(ref), {"00", "11"})
        for key in self.langs(b):
            c = counts_of(b.run(key, SHOTS, SEED))
            self.assertEqual(sum(c.values()), SHOTS, key)
            self.assertEqual(set(c), {"00", "11"}, key)          # never 01/10: entanglement preserved
            self.assertLess(tvd(c, ref), 0.03, key)

    def test_mid_circuit_measurement_semantics(self):
        b = built(MID_CIRCUIT)
        ref = reference_distribution(b.ir)
        self.assertEqual({k: round(v, 6) for k, v in ref.items()}, {"00": .25, "01": .25, "10": .25, "11": .25})
        for key in self.langs(b):
            self.assertLess(tvd(counts_of(b.run(key, SHOTS, SEED)), ref), 0.03, key)
        # H M M: second measurement of the same qubit must repeat the first (collapse)
        b2 = built("qubit q\nH q\nMEASURE q\nMEASURE q")
        for key in self.langs(b2):
            self.assertEqual(set(counts_of(b2.run(key, 2000, 5))), {"00", "11"}, key)

    def test_c_cpp_java_are_bit_identical_for_same_seed(self):
        for src in (BELL, MID_CIRCUIT, CANCEL):
            b = built(src)
            outs = {k: b.run(k, 5000, 99) for k in ("c", "cpp", "java") if k in b.cmd}
            vals = list(outs.values())
            for v in vals[1:]:
                self.assertEqual(v, vals[0])
        if "c" in built(BELL).cmd:   # and the seed really matters
            self.assertNotEqual(built(BELL).run("c", 5000, 1), built(BELL).run("c", 5000, 2))

    def test_statevector_matches_qiskit_in_every_language(self):
        b = built(NO_MEASURE)
        expect = qiskit_state(b.ir, 3)
        for key in self.langs(b):
            got = state_of(b.run(key))
            self.assertEqual(set(got), set(expect), key)
            for bits, amp in expect.items():
                self.assertAlmostEqual(abs(got[bits] - amp), 0, delta=2e-6, msg=f"{key} {bits}")

    def test_optimized_stage_has_same_statevector_as_original(self):
        src = "qubit q0\nqubit q1\nH q0\nX q0\nX q0\nH q0\nCX q0, q1\nCX q0, q1\nZ q1\nH q1\nY q0"
        orig, opt = built(src, "original"), built(src, "optimized")
        self.assertLess(len(opt.ir.ops), len(orig.ir.ops))
        for key in self.langs(opt):
            a, o = state_of(orig.run(key)), state_of(opt.run(key))
            self.assertEqual(set(a), set(o))
            for k in a:
                self.assertAlmostEqual(abs(a[k] - o[k]), 0, delta=2e-6)

    def test_mapped_stage_preserves_measurement_distribution(self):
        orig, mapped = built(ROUTING, "original"), Built(ROUTING, "mapped")   # mapped uses the default 5 physical qubits
        ref = reference_distribution(orig.ir)
        self.assertEqual(set(ref), {"000", "101"})     # H q0; CX q0,q2 -> q0 and q2 always agree, q1 stays 0
        self.assertIn("SWAP", [o.gate for o in mapped.ir.ops])
        for key in self.langs(mapped):
            self.assertLess(tvd(counts_of(mapped.run(key, SHOTS, SEED)), ref), 0.03, key)

    def test_argument_validation_in_generated_programs(self):
        b = built(BELL)
        for key in self.langs(b):
            p = subprocess.run(b.cmd[key] + ["abc"], capture_output=True, text=True)
            self.assertEqual(p.returncode, 2, key)

    def test_pauli_gates_exact_amplitudes(self):
        b = built("qubit a\nY a")                      # Y|0> = i|1>
        for key in self.langs(b):
            self.assertEqual(state_of(b.run(key)), {"1": 1j}, key)
        b = built("qubit a\nH a\nZ a\nH a")            # HZH = X  ->  |1>
        for key in self.langs(b):
            s = state_of(b.run(key))
            self.assertAlmostEqual(abs(s["1"] - 1), 0, delta=1e-6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
