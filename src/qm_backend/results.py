"""Qibo final outcomes plus complete, shot-aligned measurement histories."""

from collections import Counter
from numbers import Integral

import numpy as np
from qibo import gates
from qibo.backends import NumpyBackend
from qibo.result import MeasurementOutcomes
from qiskit.exceptions import QiskitError


def _bitstring(value, width):
    if not isinstance(value, str):
        raise RuntimeError("QM returned a non-string classified measurement")
    bits = "".join(value.split())
    if bits.startswith("0x"):
        bits = format(int(bits, 16), f"0{width}b")
    if len(bits) != width or set(bits) - {"0", "1"}:
        raise RuntimeError(f"QM returned an invalid {width}-bit measurement string")
    return bits


class QMResult(MeasurementOutcomes):
    """Standard Qibo final measurements, with all register histories retained.

    samples()/frequencies() follow Qibo's final-measurement semantics.
    register_samples()/register_frequencies() include feedback and final reads.
    joint_frequencies() preserves correlations between any selected registers.
    """

    def __init__(self, measurements, samples, *, backend, history, register_qubits,
                 mid_circuit_registers, qiskit_counts, qm_job_id, physical_qubits,
                 physical_indices, qiskit_result=None, qm_job=None):
        self._history = {name: np.array(data, dtype=np.int64, copy=True)
                         for name, data in history.items()}
        self.register_names = tuple(self._history)
        self.register_qubits = dict(register_qubits)
        self.mid_circuit_registers = tuple(mid_circuit_registers)
        self.qiskit_counts = dict(qiskit_counts)
        self.qm_job_id = qm_job_id
        self.physical_qubits = tuple(physical_qubits)
        self.physical_indices = tuple(physical_indices)
        self.qiskit_result = qiskit_result
        self.qm_job = qm_job
        super().__init__(measurements, backend=backend, samples=np.array(samples, copy=True),
                         nshots=len(samples), nqubits=len(physical_qubits))

    def register_samples(self, binary=True):
        """All named registers, Qibo bit order; row i is the same shot everywhere."""
        return {name: data.copy() if binary else self.backend.samples_to_decimal(data, data.shape[1])
                for name, data in self._history.items()}

    def register_frequencies(self, binary=True):
        return {name: Counter("".join(str(int(bit)) for bit in row) if binary
                              else int("".join(str(int(bit)) for bit in row), 2)
                              for row in data)
                for name, data in self._history.items()}

    def joint_frequencies(self, registers=None, binary=True):
        """Joint counts in requested register order; binary keys use spaces."""
        names = self.register_names if registers is None else tuple(registers)
        if not names or len(set(names)) != len(names) or any(n not in self._history for n in names):
            raise ValueError("Choose distinct register names present in register_names")
        result = Counter()
        for shot in range(self.nshots):
            bits = ["".join(str(int(bit)) for bit in self._history[name][shot]) for name in names]
            key = " ".join(bits) if binary else tuple(int(value, 2) for value in bits)
            result[key] += 1
        return result

    def probabilities(self, qubits=None):
        """Empirical final probabilities; unmeasured qubits have no inferred state."""
        measured = self.measurement_gate.qubits
        chosen = tuple(measured) if qubits is None else tuple(qubits)
        if len(set(chosen)) != len(chosen) or not set(chosen) <= set(measured):
            raise ValueError("Hardware probabilities require distinct, finally measured logical qubits")
        columns = [measured.index(qubit) for qubit in chosen]
        samples = self.samples()[:, columns]
        values = self.backend.samples_to_decimal(samples, len(columns))
        return np.bincount(values, minlength=2 ** len(columns)) / self.nshots

    def to_dict(self):
        payload = super().to_dict()
        payload.update(history=self.register_samples(), register_qubits=self.register_qubits,
                       mid_circuit_registers=self.mid_circuit_registers, qiskit_counts=self.qiskit_counts,
                       qm_job_id=self.qm_job_id, physical_qubits=self.physical_qubits,
                       physical_indices=self.physical_indices)
        return payload

    @classmethod
    def from_dict(cls, payload):
        """Restore data without a machine connection; live job objects are omitted."""
        return cls([gates.M.load(gate) for gate in payload["measurements"]], payload["samples"],
                   backend=NumpyBackend(), history=payload["history"],
                   register_qubits=payload["register_qubits"],
                   mid_circuit_registers=payload["mid_circuit_registers"],
                   qiskit_counts=payload["qiskit_counts"], qm_job_id=payload["qm_job_id"],
                   physical_qubits=payload["physical_qubits"], physical_indices=payload["physical_indices"])


def decode_result(prepared, result, *, backend, job, nshots):
    """Decode actual per-shot memory; never invent shot order from histogram counts."""
    if not result.success or len(result.results) != 1 or not result.results[0].success:
        raise RuntimeError("QM reported an unsuccessful or unexpected circuit result")
    experiment = result.results[0]
    if experiment.shots != nshots:
        raise RuntimeError(f"QM reported {experiment.shots} shots; expected {nshots}")
    header = experiment.header
    header = header if isinstance(header, dict) else header.to_dict()
    if tuple((name, size) for name, size in header.get("creg_sizes", ())) != prepared.registers:
        raise RuntimeError("QM result register metadata does not match the prepared circuit")
    width = prepared.native.num_clbits
    counts = result.get_counts(0)
    normalized = Counter()
    for key, count in counts.items():
        if isinstance(count, bool) or not isinstance(count, Integral) or count < 0:
            raise RuntimeError("QM returned invalid shot counts")
        normalized[_bitstring(key, width)] += int(count)
    try:
        memory = [_bitstring(value, width) for value in result.get_memory(0)]
    except (KeyError, AttributeError, TypeError, QiskitError) as error:
        raise RuntimeError("QM did not return per-shot memory requested with memory=True") from error
    if len(memory) != nshots or sum(normalized.values()) != nshots or Counter(memory) != normalized:
        raise RuntimeError("QM memory/counts do not agree with the requested shots")
    # Qiskit's rightmost bit is clbit 0. Each register below is then expressed
    # in index order, matching the exporter's Qibo measurement order.
    samples = np.array([[int(bit) for bit in value[::-1]] for value in memory], dtype=np.int64)
    history = {}
    for register in prepared.native.cregs:
        columns = [prepared.native.find_bit(bit).index for bit in register]
        history[register.name] = samples[:, columns]
    final = [binding for binding in prepared.measurements if not binding.mid_circuit]
    final_gates = [gates.M(*binding.qubits, register_name=binding.register) for binding in final]
    final_samples = np.concatenate([history[binding.register] for binding in final], axis=1)
    outcome = QMResult(
        final_gates, final_samples, backend=backend, history=history,
        register_qubits={binding.register: binding.qubits for binding in prepared.measurements},
        mid_circuit_registers=tuple(binding.register for binding in prepared.measurements if binding.mid_circuit),
        qiskit_counts=counts, qm_job_id=job.job_id(),
        physical_qubits=prepared.physical_qubits, physical_indices=prepared.physical_indices,
        qiskit_result=result, qm_job=job,
    )
    # Update measurement handles only after all validation succeeds. The returned
    # result owns independent final gates/history, so future executions do not
    # overwrite earlier results.
    for binding in prepared.measurements:
        binding.gate.result.reset()
        binding.gate.result.register_samples(history[binding.register].copy())
    return outcome
