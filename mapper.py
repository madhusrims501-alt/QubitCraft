"""Circuit construction and hardware mapping using Qiskit's transpiler."""
from qiskit import QuantumCircuit, transpile
from qiskit.transpiler import CouplingMap
from lexer import QubitCraftError

BASIS = ["h", "x", "y", "z", "cx", "swap", "measure"]


def build_circuit(qubits, ops, measure=True):
    idx = {q: i for i, q in enumerate(qubits)}
    qc = QuantumCircuit(len(qubits), sum(o["gate"] == "MEASURE" for o in ops) if measure else 0)
    c = 0
    for o in ops:
        qi = [idx[q] for q in o["qubits"]]
        if o["gate"] == "MEASURE":
            if measure:
                qc.measure(qi[0], c)
                c += 1
        else:
            getattr(qc, o["gate"].lower())(*qi)
    return qc


def gate_count(qc):
    return sum(v for k, v in qc.count_ops().items() if k != "measure")


def topology_edges(topology, n):
    if topology not in ("linear", "ring"):
        raise QubitCraftError("mapping", "Topology must be 'linear' or 'ring'.")
    if topology == "ring" and n < 3:
        raise QubitCraftError("mapping", "A ring topology needs at least 3 physical qubits.")
    edges = [(i, i + 1) for i in range(n - 1)]
    if topology == "ring":
        edges.append((n - 1, 0))
    return edges


def map_circuit(qc, topology, n):
    """Transpile onto an explicit coupling map (optimization_level=0 so only routing is added)."""
    if qc.num_qubits > n:
        raise QubitCraftError("mapping", f"Program uses {qc.num_qubits} qubits but hardware has only {n}.")
    edges = topology_edges(topology, n)
    cm = CouplingMap()
    for i in range(n):
        cm.add_physical_qubit(i)
    for a, b in edges:
        cm.add_edge(a, b)
        cm.add_edge(b, a)
    tc = transpile(qc, coupling_map=cm, basis_gates=BASIS, optimization_level=0, seed_transpiler=7)
    initial = list(tc.layout.initial_index_layout(filter_ancillas=True))
    try:
        final = list(tc.layout.final_index_layout(filter_ancillas=True))
    except Exception:
        final = initial
    eset = {frozenset(e) for e in edges}
    unsupported = []
    for inst in qc.data:
        if inst.operation.name == "cx":
            a, b = (qc.find_bit(q).index for q in inst.qubits)
            if frozenset((initial[a], initial[b])) not in eset:
                unsupported.append({"logical": [a, b], "physical": [initial[a], initial[b]]})
    swaps = [[tc.find_bit(q).index for q in i.qubits] for i in tc.data if i.operation.name == "swap"]
    return {"circuit": tc, "edges": edges, "initial": initial, "final": final,
            "unsupported": unsupported, "swaps": swaps}
