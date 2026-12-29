"""Lexical analysis: source text -> list of tokens (type, value, line, col)."""
import re

GATES = {"H", "X", "Y", "Z", "CX"}


class QubitCraftError(Exception):
    """Compiler error carrying the phase, a readable message and a line number."""
    def __init__(self, phase, message, line=None):
        super().__init__(message)
        self.phase, self.message, self.line = phase, message, line

    def to_dict(self):
        return {"phase": self.phase, "line": self.line, "message": self.message}


def tokenize(src):
    tokens = []
    for ln, raw in enumerate(src.splitlines(), 1):
        first = True
        for m in re.finditer(r"[A-Za-z_]\w*|,|\S", raw.split("#")[0]):
            w = m.group()
            if w == ",":
                t = "COMMA"
            elif re.fullmatch(r"[A-Za-z_]\w*", w):
                if first:  # first word of a line must be a command
                    u = w.upper()
                    t = {"QUBIT": "KEYWORD", "MEASURE": "MEASURE"}.get(u, "GATE" if u in GATES else None)
                    if t is None:
                        raise QubitCraftError("lexical", f"Unknown command '{w}'. Use qubit, H, X, Y, Z, CX or MEASURE.", ln)
                    w = u
                else:
                    t = "QUBIT_ID"
            else:
                raise QubitCraftError("lexical", f"Illegal character '{w}'.", ln)
            first = False
            tokens.append({"type": t, "value": w, "line": ln, "col": m.start() + 1})
    return tokens
