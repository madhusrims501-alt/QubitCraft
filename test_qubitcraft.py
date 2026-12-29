import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from lexer import tokenize, QubitCraftError
from parser import parse
from optimizer import program_ops, optimize, verify
from compiler import compile_program
from app import app


def ops_of(src):
    return program_ops(parse(tokenize(src)))


class TestParsing(unittest.TestCase):
    def test_tokens(self):
        t = tokenize("qubit q0\nCX q0, q1\nMEASURE q0")
        self.assertEqual([x["type"] for x in t][:2], ["KEYWORD", "QUBIT_ID"])
        self.assertIn("COMMA", [x["type"] for x in t])
        self.assertEqual(t[-2]["type"], "MEASURE")

    def test_ast(self):
        a = parse(tokenize("qubit a\nqubit b\nH a\nCX a, b"))
        self.assertEqual(a["qubits"], ["a", "b"])
        self.assertEqual(a["body"][-1]["qubits"], ["a", "b"])

    def test_errors_have_lines(self):
        for src, phase, line in [("qubit q0\nFOO q0", "lexical", 2), ("qubit q0\nH q1", "syntax", 2),
                                 ("qubit q0\nCX q0 q0", "syntax", 2), ("qubit q0\nqubit q0", "syntax", 2),
                                 ("qubit q0\nH q0 $", "lexical", 2)]:
            with self.assertRaises(QubitCraftError) as c:
                parse(tokenize(src))
            self.assertEqual((c.exception.phase, c.exception.line), (phase, line))


class TestOptimizer(unittest.TestCase):
    def test_cancel_basic(self):
        for g in ["H q0\nH q0", "X q0\nX q0", "CX q0, q1\nCX q0, q1"]:
            self.assertEqual(optimize(ops_of("qubit q0\nqubit q1\n" + g))[0], [])

    def test_nested_and_disjoint(self):
        self.assertEqual(optimize(ops_of("qubit q0\nqubit q1\nH q0\nX q1\nH q0"))[0][0]["gate"], "X")
        self.assertEqual(optimize(ops_of("qubit q0\nH q0\nX q0\nX q0\nH q0"))[0], [])

    def test_not_cancelled(self):
        self.assertEqual(len(optimize(ops_of("qubit q0\nqubit q1\nCX q0, q1\nCX q1, q0"))[0]), 2)
        self.assertEqual(len(optimize(ops_of("qubit q0\nH q0\nMEASURE q0\nH q0"))[0]), 3)
        self.assertEqual(len(optimize(ops_of("qubit q0\nqubit q1\nCX q0, q1\nX q1\nCX q0, q1"))[0]), 3)

    def test_verified(self):
        o = ops_of("qubit q0\nqubit q1\nH q0\nCX q0, q1\nCX q0, q1\nH q0\nX q1")
        new, log = optimize(o)
        self.assertEqual(len(log), 2)
        self.assertTrue(verify(["q0", "q1"], o, new))


class TestMapping(unittest.TestCase):
    def test_linear_needs_swap(self):
        r = compile_program("qubit q0\nqubit q1\nqubit q2\nCX q0, q2", "linear", 3)
        self.assertEqual(r["stats"]["swap_count"], 1)
        self.assertEqual(len(r["mapping"]["unsupported_interactions"]), 1)
        self.assertLess(r["stats"]["reduction_final_pct"], 0)  # negative reduction is reported

    def test_ring_no_swap(self):
        r = compile_program("qubit a\nqubit b\nqubit c\nqubit d\nCX a, d", "ring", 4)
        self.assertEqual(r["stats"]["swap_count"], 0)

    def test_too_many_qubits_and_zero_reduction(self):
        with self.assertRaises(QubitCraftError):
            compile_program("qubit a\nqubit b\nH a", "linear", 1)
        self.assertEqual(compile_program("qubit a\nH a", "linear", 2)["stats"]["reduction_final_pct"], 0.0)


class TestAPI(unittest.TestCase):
    def test_api(self):
        c = app.test_client()
        self.assertEqual(c.get("/api/health").json["status"], "ok")
        r = c.post("/api/compile", json={"code": "qubit q0\nH q0\nH q0\nMEASURE q0", "topology": "linear", "num_physical": 3})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json["stats"]["optimized_gates"], 0)
        self.assertEqual(c.post("/api/compile", json={"code": "H q0"}).status_code, 400)
        self.assertEqual(c.post("/api/compile", data="x").status_code, 400)
        self.assertEqual(c.post("/api/compile", json={"code": "qubit a", "num_physical": 99}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
