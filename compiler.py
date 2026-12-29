"""Full pipeline: lex -> parse -> optimize -> map -> statistics."""
from lexer import tokenize, QubitCraftError
from parser import parse
from optimizer import program_ops, optimize, verify
from mapper import build_circuit, gate_count, map_circuit


def draw(qc):
    return str(qc.draw("text", fold=-1))


def front_end(code):
    """Lex + parse with the program-level checks; shared by compile_program and the code generators."""
    if len(code) > 5000:
        raise QubitCraftError("syntax", "Program is longer than 5000 characters.")
    tokens = tokenize(code)
    if not tokens:
        raise QubitCraftError("syntax", "The program is empty. Start with a declaration such as: qubit q0")
    ast = parse(tokens)
    if not ast["qubits"]:
        raise QubitCraftError("syntax", "Declare at least one qubit, e.g. qubit q0")
    return tokens, ast


def compile_program(code, topology, n):
    tokens, ast = front_end(code)
    qubits = ast["qubits"]
    ops = program_ops(ast)
    opt, log = optimize(ops)
    orig_qc, opt_qc = build_circuit(qubits, ops), build_circuit(qubits, opt)
    m = map_circuit(opt_qc, topology, n)
    mapped = m["circuit"]
    og, fg = gate_count(orig_qc), gate_count(mapped)
    pct = lambda a, b: round((a - b) / a * 100, 2) if a else 0.0
    return {
        "tokens": tokens, "ast": ast,
        "optimization": {"log": log, "removed_gates": 2 * len(log), "verified_equivalent": verify(qubits, ops, opt),
                         "note": "Verification compares the unitary parts (measurements excluded); cancellations never cross a MEASURE."},
        "mapping": {"topology": topology, "num_physical": n, "edges": m["edges"],
                    "initial": dict(zip(qubits, m["initial"])), "final": dict(zip(qubits, m["final"])),
                    "unsupported_interactions": m["unsupported"], "swaps": m["swaps"]},
        "circuits": {"original": draw(orig_qc), "optimized": draw(opt_qc), "mapped": draw(mapped)},
        "stats": {"original_gates": og, "optimized_gates": gate_count(opt_qc), "final_gates": fg,
                  "original_depth": orig_qc.depth(), "optimized_depth": opt_qc.depth(), "final_depth": mapped.depth(),
                  "swap_count": len(m["swaps"]),
                  "reduction_after_optimization_pct": pct(og, gate_count(opt_qc)),
                  "reduction_final_pct": pct(og, fg)},
    }
