"""Syntax analysis: tokens -> AST, with semantic checks (declared qubits, CX operands)."""
from lexer import QubitCraftError


def parse(tokens):
    lines = {}
    for t in tokens:
        lines.setdefault(t["line"], []).append(t)
    body, declared = [], []

    def err(msg, ln):
        raise QubitCraftError("syntax", msg, ln)

    for ln in sorted(lines):
        cmd, args = lines[ln][0], lines[ln][1:]
        if cmd["type"] not in ("KEYWORD", "GATE", "MEASURE"):
            err("A statement must start with qubit, a gate name or MEASURE.", ln)
        v = cmd["value"]
        two = v == "CX"
        shape = ["QUBIT_ID", "COMMA", "QUBIT_ID"] if two else ["QUBIT_ID"]
        if [a["type"] for a in args] != shape:
            usage = "CX q0, q1" if two else f"{v.lower() if v == 'QUBIT' else v} q0"
            err(f"Invalid arguments for {v}. Expected: {usage}", ln)
        names = [a["value"] for a in args if a["type"] == "QUBIT_ID"]
        if v == "QUBIT":
            if names[0] in declared:
                err(f"Qubit '{names[0]}' is already declared.", ln)
            declared.append(names[0])
            body.append({"type": "QubitDecl", "name": names[0], "line": ln})
            continue
        for n in names:
            if n not in declared:
                err(f"Qubit '{n}' is used before it is declared.", ln)
        if two and names[0] == names[1]:
            err("CX needs two different qubits (control and target).", ln)
        if v == "MEASURE":
            body.append({"type": "Measure", "qubit": names[0], "line": ln})
        else:
            body.append({"type": "Gate", "gate": v, "qubits": names, "line": ln})
    return {"type": "Program", "qubits": declared, "body": body}
