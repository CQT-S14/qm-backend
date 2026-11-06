"""The demonstrated Qibo/QASM 3/Qiskit pipeline, without hardware execution."""

from dataclasses import dataclass
import re
from typing import Any

from qibo import Circuit
from qibo import gates
from qibo.models._qasm3 import QASM3Exporter
import qiskit.qasm3
from qiskit import ClassicalRegister, transpile
from qiskit.circuit import Clbit
from qiskit.circuit.controlflow import IfElseOp
from qiskit.transpiler import Layout


@dataclass(frozen=True)
class QUAPreflight:
    """Offline compiler output and the dynamic branch lines inspected."""

    compilation: Any
    qua_script: str
    branch_lines: tuple[str, ...]


@dataclass(frozen=True)
class MeasurementBinding:
    """A distinct measurement event and its actual exported register name."""

    gate: Any
    register: str
    qubits: tuple[int, ...]
    mid_circuit: bool


@dataclass(frozen=True)
class PreparedCircuit:
    """Inspectable stages; this object does not execute or submit anything.

    Qiskit circuits remain mutable. A preflight describes the native circuit at
    preparation time; modifying it invalidates that check.
    """

    qasm3: str
    imported: Any
    placed: Any
    native: Any
    physical_qubits: tuple[str, ...]
    physical_indices: tuple[int, ...]
    registers: tuple[tuple[str, int], ...]
    preflight: QUAPreflight | None
    measurements: tuple[MeasurementBinding, ...]


def _instructions(circuit, qubits=None, clbits=None):
    """Walk blocks with operands resolved to the outer circuit's wire indices."""
    if qubits is None:
        qubits = tuple(range(circuit.num_qubits))
    if clbits is None:
        clbits = tuple(range(circuit.num_clbits))
    for item in circuit.data:
        qargs = tuple(qubits[circuit.find_bit(bit).index] for bit in item.qubits)
        cargs = tuple(clbits[circuit.find_bit(bit).index] for bit in item.clbits)
        yield item.operation, qargs, cargs
        for block in getattr(item.operation, "blocks", ()):
            yield from _instructions(block, qargs, cargs)


def _condition_key(condition, circuit, clbits):
    operand, value = condition
    if isinstance(operand, ClassicalRegister):
        bits = tuple(clbits[circuit.find_bit(bit).index] for bit in operand)
    elif isinstance(operand, Clbit):
        bits = (clbits[circuit.find_bit(operand).index],)
    else:
        raise ValueError("Only QASM-imported bit/register conditions are supported")
    return bits, int(value)


def _structure(circuit, qubits=None, clbits=None):
    """Describe measurements and feedback, ignoring unitary decompositions."""
    if qubits is None:
        qubits = tuple(range(circuit.num_qubits))
    if clbits is None:
        clbits = tuple(range(circuit.num_clbits))
    measurements = []
    branches = []
    for item in circuit.data:
        operation = item.operation
        qargs = tuple(qubits[circuit.find_bit(bit).index] for bit in item.qubits)
        cargs = tuple(clbits[circuit.find_bit(bit).index] for bit in item.clbits)
        if operation.name == "measure":
            measurements.append((qargs, cargs))
        elif isinstance(operation, IfElseOp):
            branches.append((
                "if_else", _condition_key(operation.condition, circuit, clbits),
                tuple(_structure(block, qargs, cargs) for block in operation.blocks),
            ))
        elif getattr(operation, "blocks", ()):
            raise ValueError(f"Unsupported Qiskit control-flow operation: {operation.name}")
    # Qiskit's DAG ordering can interleave independent measurements and feedback
    # differently. Compare the measured wires and branch tree separately.
    return tuple(sorted(measurements)), tuple(branches)


def _connection_state(backend):
    return backend._qmm, backend._qm


def _require_unchanged_connections(backend, previous):
    if any(current is not old for current, old in zip(_connection_state(backend), previous)):
        raise RuntimeError("Offline preparation opened or replaced a QM connection")


def _preflight(backend, native, expected_registers):
    from qm import generate_qua_script

    connections = _connection_state(backend)
    try:
        compilation = backend.quantum_circuit_to_qua(native)
        script = generate_qua_script(compilation.qua_program)
    finally:
        _require_unchanged_connections(backend, connections)
    if re.search(r"with\s+(?:if_|elif_|case_)\(\s*False\s*\)", script):
        raise RuntimeError("QUA compiler reduced a feedback branch to constant False")
    lines = tuple(
        line.strip() for line in script.splitlines()
        if re.search(r"with\s+(?:if_|elif_|case_)\(", line)
    )
    expected_branches = sum(
        isinstance(operation, IfElseOp) for operation, _, _ in _instructions(native)
    )
    if len(lines) < expected_branches:
        raise RuntimeError("QUA compilation did not retain the expected feedback branches")
    if set(compilation.outputs.table) != {name for name, _ in expected_registers}:
        raise RuntimeError("QUA compilation changed the expected measurement outputs")
    return QUAPreflight(compilation=compilation, qua_script=script, branch_lines=lines)


def prepare_circuit(backend, circuit, *, preflight=True):
    """Export, place, transpile and optionally compile to QUA offline.

    Keep the same two optimization-level-0 transpile calls as the working demos.
    Reject movement outside the supplied physical set and changed measurement /
    feedback structure rather than silently accepting unverified routing.
    """
    if not isinstance(circuit, Circuit):
        raise TypeError("prepare_circuit expects a Qibo Circuit")
    if not isinstance(preflight, bool):
        raise TypeError("preflight must be True or False")
    if circuit.accelerators:
        raise ValueError("Distributed circuits are unsupported by this QM pipeline")
    if circuit.nqubits != len(backend.physical_qubits):
        raise ValueError(
            f"Circuit has {circuit.nqubits} logical qubits, but physical_qubits "
            f"contains {len(backend.physical_qubits)} names"
        )
    downstream = backend.qiskit_backend
    connections = _connection_state(downstream)
    allocation = QASM3Exporter(circuit, qiskit_compatible=True, reuse_registers=False)
    bindings = []
    for position, gate in enumerate(circuit.queue):
        if not isinstance(gate, gates.M):
            continue
        if gate.has_bitflip_noise():
            raise ValueError("Simulated measurement bit-flip noise is unsupported on hardware")
        mid_circuit = position in allocation.registers
        bindings.append(MeasurementBinding(
            gate=gate, register=allocation.registers.get(position, gate.register_name),
            qubits=tuple(sorted(gate.target_qubits)) if mid_circuit else gate.target_qubits,
            mid_circuit=mid_circuit,
        ))
    final_qubits = [q for binding in bindings if not binding.mid_circuit for q in binding.qubits]
    if not bindings:
        raise ValueError("The QM measurement pipeline requires a measured circuit")
    if not final_qubits:
        raise ValueError("Hardware results require at least one final non-feedback measurement")
    if len(set(final_qubits)) != len(final_qubits):
        raise ValueError("Repeated final measurements are unsupported; use collapsing measurements for earlier reads")
    qasm = circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False)
    imported = qiskit.qasm3.loads(qasm)
    if imported.num_qubits != circuit.nqubits or len(imported.qregs) != 1:
        raise RuntimeError("QASM import changed the expected logical qubit register")
    registers = tuple((register.name, register.size) for register in imported.cregs)
    if not registers:
        raise ValueError("The QM measurement pipeline requires a measured circuit")

    indices = backend.physical_indices
    expected_structure = _structure(imported, qubits=indices)
    layout = Layout.from_intlist(list(indices), imported.qregs[0])
    placed = transpile(imported, initial_layout=layout, optimization_level=0)
    for logical, physical in enumerate(indices):
        if placed.layout.initial_layout[imported.qubits[logical]] != physical:
            raise RuntimeError("Initial placement changed the supplied logical-to-physical mapping")
    native = transpile(placed, backend=downstream, optimization_level=0)
    for stage, candidate in (("placement", placed), ("QM target translation", native)):
        if tuple((r.name, r.size) for r in candidate.cregs) != registers:
            raise RuntimeError(f"{stage} changed the measurement registers")
        if _structure(candidate) != expected_structure:
            raise RuntimeError(f"{stage} changed measurement placement or classical control flow")

    allowed = set(indices)
    for operation, qargs, _ in _instructions(native):
        if not set(qargs) <= allowed:
            raise ValueError(
                "QM transpilation used qubits outside the supplied placement; "
                "choose a placement suitable for this circuit"
            )
        if isinstance(operation, IfElseOp) or operation.name == "barrier":
            continue
        if not downstream.target.instruction_supported(operation_name=operation.name, qargs=qargs):
            raise ValueError(f"QM target does not support {operation.name!r} on physical indices {qargs}")
    checked = _preflight(downstream, native, registers) if preflight else None
    _require_unchanged_connections(downstream, connections)
    return PreparedCircuit(
        qasm3=qasm, imported=imported, placed=placed, native=native,
        physical_qubits=backend.physical_qubits, physical_indices=indices,
        registers=registers, preflight=checked, measurements=tuple(bindings),
    )
