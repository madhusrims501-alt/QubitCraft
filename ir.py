"""Shared intermediate representation (IR) used by every code generator.

The IR is deliberately tiny and exact: an ordered list of operations on numbered qubits.
  * Qubit i is the i-th declared qubit (q0 -> 0). Index 0 is the least-significant bit of a basis state,
    exactly like Qiskit.
  * Every MEASURE writes a *new* classical bit. Bit k belongs to the k-th MEASURE statement (program order),
    exactly like backend/mapper.py:build_circuit.
  * Gates: H, X, Y, Z, CX (control, target) and SWAP (only produced by the hardware mapper).
"""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from lexer import QubitCraftError

MAX_QUBITS = 20      # dense statevector: 2**20 complex amplitudes = 16 MiB per generated program
MAX_CBITS = 63       # classical register is stored in one 64-bit integer (63 keeps it a positive Java long)
ARITY = {"H": 1, "X": 1, "Y": 1, "Z": 1, "CX": 2, "SWAP": 2, "MEASURE": 1}
STAGES = ("original", "optimized", "mapped")


@dataclass(frozen=True)
class IROp:
    gate: str                        # H X Y Z CX SWAP MEASURE
    qubits: Tuple[int, ...]          # qubit indices (CX: control, target)
    cbit: Optional[int] = None       # classical bit index, MEASURE only
    line: Optional[int] = None       # source line (None for mapper-generated operations)

    def to_dict(self):
        return {"gate": self.gate, "qubits": list(self.qubits), "cbit": self.cbit, "line": self.line}


@dataclass
class IRProgram:
    stage: str
    qubit_names: List[str]
    ops: List[IROp]
    shots: int = 1024
    seed: int = 42
    notes: List[str] = field(default_factory=list)

    @property
    def num_qubits(self):
        return len(self.qubit_names)

    @property
    def num_clbits(self):
        return sum(o.gate == "MEASURE" for o in self.ops)

    def validate(self):
        def fail(msg):
            raise QubitCraftError("codegen", msg)
        if not 1 <= self.num_qubits <= MAX_QUBITS:
            fail(f"Generated simulators support 1 to {MAX_QUBITS} qubits (the program has {self.num_qubits}).")
        if self.num_clbits > MAX_CBITS:
            fail(f"Generated programs support at most {MAX_CBITS} MEASURE operations (the program has {self.num_clbits}).")
        seen = set()
        for o in self.ops:
            if o.gate not in ARITY or len(o.qubits) != ARITY[o.gate]:
                fail(f"Operation {o.gate} {list(o.qubits)} has no QubitCraft IR equivalent.")
            if any(not 0 <= q < self.num_qubits for q in o.qubits) or len(set(o.qubits)) != len(o.qubits):
                fail(f"Operation {o.gate} {list(o.qubits)} uses invalid qubit indices.")
            if o.gate == "MEASURE":
                if o.cbit is None or o.cbit in seen:
                    fail("Every MEASURE must write its own classical bit.")
                seen.add(o.cbit)
        if seen != set(range(len(seen))):
            fail("Classical bits must be numbered 0..m-1 without gaps.")
        return self

    def to_text(self):
        lines = [f"# stage={self.stage} qubits={self.num_qubits} cbits={self.num_clbits}"]
        for o in self.ops:
            args = " ".join(str(q) for q in o.qubits)
            lines.append(f"{o.gate} {args}" + (f" -> c{o.cbit}" if o.gate == "MEASURE" else ""))
        return "\n".join(lines)

    def to_dict(self):
        return {"stage": self.stage, "qubit_names": self.qubit_names, "num_qubits": self.num_qubits,
                "num_clbits": self.num_clbits, "ops": [o.to_dict() for o in self.ops],
                "shots": self.shots, "seed": self.seed, "notes": self.notes, "text": self.to_text()}


def ir_from_ops(qubits, ops, stage="original", **kw):
    """Source-level operations (optimizer.program_ops format, original or optimized) -> IR."""
    idx = {q: i for i, q in enumerate(qubits)}
    out, c = [], 0
    for o in ops:
        qi = tuple(idx[q] for q in o["qubits"])
        if o["gate"] == "MEASURE":
            out.append(IROp("MEASURE", qi, cbit=c, line=o.get("line")))
            c += 1
        else:
            out.append(IROp(o["gate"], qi, line=o.get("line")))
    return IRProgram(stage, list(qubits), out, **kw).validate()


def ir_from_circuit(qc, names, stage="mapped", **kw):
    """Qiskit circuit produced by mapper.map_circuit -> IR (physical qubit indices, explicit classical bits)."""
    out = []
    for inst in qc.data:
        name = inst.operation.name
        if name == "barrier":
            continue
        if name not in ("h", "x", "y", "z", "cx", "swap", "measure"):
            raise QubitCraftError("codegen", f"The mapped circuit contains '{name}', which has no QubitCraft IR equivalent; "
                                              "refusing to generate code that would change the circuit.")
        qs = tuple(qc.find_bit(q).index for q in inst.qubits)
        cb = qc.find_bit(inst.clbits[0]).index if name == "measure" else None
        out.append(IROp(name.upper(), qs, cbit=cb))
    return IRProgram(stage, list(names), out, **kw).validate()
