"""Optimization: cancels adjacent self-inverse gates and validates the result with Qiskit."""
from qiskit.quantum_info import Operator
from mapper import build_circuit

SELF_INVERSE = {"H", "X", "Y", "Z", "CX"}


def program_ops(ast):
    ops = []
    for n in ast["body"]:
        if n["type"] == "Gate":
            ops.append({"gate": n["gate"], "qubits": n["qubits"], "line": n["line"]})
        elif n["type"] == "Measure":
            ops.append({"gate": "MEASURE", "qubits": [n["qubit"]], "line": n["line"]})
    return ops


def optimize(ops):
    """Cancel G,G when no operation touching the same qubits lies between them.
    A per-qubit stack means nested pairs (H X X H) cancel too; MEASURE is a barrier."""
    kept, stacks, log = [], {}, []
    for op in ops:
        qs = op["qubits"]
        tops = {stacks[q][-1] if stacks.get(q) else None for q in qs}
        if op["gate"] in SELF_INVERSE and len(tops) == 1 and None not in tops:
            j = next(iter(tops))
            prev = kept[j]
            if prev["gate"] == op["gate"] and prev["qubits"] == qs:
                for q in qs:
                    stacks[q].pop()
                kept[j] = None
                log.append({"rule": "self-inverse cancellation", "gate": op["gate"], "qubits": qs,
                            "lines": [prev["line"], op["line"]],
                            "reason": f"{op['gate']} on {', '.join(qs)} (lines {prev['line']} and {op['line']}) are consecutive on those qubits; "
                                      f"{op['gate']} x {op['gate']} = identity, so both were removed."})
                continue
        kept.append(op)
        for q in qs:
            stacks.setdefault(q, []).append(len(kept) - 1)
    return [o for o in kept if o], log


def verify(qubits, before, after):
    """True/False = unitary parts compared with Qiskit Operator (up to global phase); None = not checked."""
    if len(qubits) > 10:
        return None
    a = build_circuit(qubits, before, measure=False)
    b = build_circuit(qubits, after, measure=False)
    return bool(Operator(a).equiv(Operator(b)))
