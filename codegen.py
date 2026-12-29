"""Multi-language code generation pipeline:
QubitCraft source -> lexer -> parser -> (optimizer) -> (mapper) -> shared IR -> C / C++ / Java / Python generators."""
from lexer import QubitCraftError
from compiler import front_end
from optimizer import program_ops, optimize
from mapper import build_circuit, map_circuit
from ir import IRProgram, STAGES, MAX_QUBITS, MAX_CBITS, ir_from_ops, ir_from_circuit
from generators import generate_all

MAX_SHOTS = 1_000_000
MAX_SEED = 2 ** 32 - 1


def build_ir(code, stage="original", topology="linear", n=5, shots=1024, seed=42):
    if stage not in STAGES:
        raise QubitCraftError("request", f"'stage' must be one of: {', '.join(STAGES)}.")
    tokens, ast = front_end(code)
    qubits = ast["qubits"]
    ops = program_ops(ast)
    kw = {"shots": shots, "seed": seed}
    if stage == "original":
        return ir_from_ops(qubits, ops, "original", **kw)
    opt, log = optimize(ops)
    if stage == "optimized":
        ir = ir_from_ops(qubits, opt, "optimized", **kw)
        ir.notes.append(f"Optimizer removed {2 * len(log)} gate(s); equivalence was verified by the optimizer (unitary part).")
        return ir
    m = map_circuit(build_circuit(qubits, opt), topology, n)     # mapper raises QubitCraftError if it cannot fit
    ir = ir_from_circuit(m["circuit"], [f"P{i}" for i in range(n)], "mapped", **kw)
    ir.notes.append(f"Mapped to a {topology} chain of {n} physical qubits with {len(m['swaps'])} SWAP(s). "
                    "Qubit indices below are PHYSICAL qubits: " +
                    ", ".join(f"{q}=P{p}" for q, p in zip(qubits, m["initial"])) + ".")
    return ir


def limitations(ir):
    notes = [
        f"Generated C, C++ and Java programs are dense statevector simulators (2^n amplitudes), so they are limited to "
        f"{MAX_QUBITS} qubits and {MAX_CBITS} MEASURE operations per program; larger programs are rejected, never approximated.",
        "Every QubitCraft construct (qubit, H, X, Y, Z, CX, MEASURE) is represented exactly. The language has no parameters, "
        "loops or classical control, so nothing is dropped or reinterpreted.",
        "MEASURE is a projective measurement that collapses the state; each MEASURE writes a new classical bit "
        "(k-th MEASURE -> bit k). Results are printed most-significant bit first, like Qiskit.",
        "C, C++ and Java share one SplitMix64 generator, so they print identical counts for the same seed. "
        "Python/Qiskit samples with Qiskit's own RNG: same distribution, different individual counts.",
    ]
    if ir.num_clbits == 0:
        notes.append("The circuit has no MEASURE, so each program prints the exact final statevector instead of counts.")
    if ir.stage == "optimized":
        notes.append("Stage 'optimized': the code follows the optimizer's output (adjacent self-inverse gates cancelled), "
                     "not the literal source gate list.")
    if ir.stage == "mapped":
        notes.append("Stage 'mapped': the code follows the transpiled circuit, including routing SWAPs, on physical qubits. "
                     "The router may reorder independent gates, but never gates that share a qubit. "
                     "Measurement counts equal those of the source program; the unmeasured statevector is permuted by the layout.")
    return notes


def generate_code(code, stage="original", topology="linear", n=5, shots=1024, seed=42):
    ir = build_ir(code, stage, topology, n, shots, seed)
    return {"stage": stage, "ir": ir.to_dict(), "outputs": generate_all(ir), "limitations": limitations(ir)}
