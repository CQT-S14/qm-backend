"""Qibo circuit execution through the dedicated Qiskit/QM pipeline."""

from collections.abc import Sequence
from numbers import Integral

from qibo.backends import NumpyBackend

from .setup import create_qiskit_backend, load_machine, resolve_configuration_path


class QMBackend(NumpyBackend):
    """Configure the demonstrated QM route without opening a machine connection.

    NumPy supplies classical array helpers; circuit execution delegates to QM.

    Args:
        platform: Configuration-folder name under QM_BACKEND_PLATFORMS.
        configuration_path: Explicit directory, as an alternative to platform.
        physical_qubits: Physical names in logical-wire order, e.g. ("q15", "q19").
        cz_macro: Existing pair macro to expose as cz, default cz_flattop.
    """

    def __init__(self, *, physical_qubits, platform=None, configuration_path=None, cz_macro="cz_flattop"):
        if isinstance(physical_qubits, (str, bytes)) or not isinstance(
            physical_qubits, Sequence
        ):
            raise TypeError("physical_qubits must be a sequence of physical qubit names")
        names = tuple(physical_qubits)
        if not names or any(not isinstance(name, str) or not name.strip() for name in names):
            raise ValueError("physical_qubits must contain nonempty physical qubit names")
        if len(set(names)) != len(names):
            raise ValueError("physical_qubits must not contain duplicate names")
        if not isinstance(cz_macro, str) or not cz_macro.strip():
            raise ValueError("cz_macro must be a nonempty macro name")

        super().__init__()
        self.name = "qm-backend"
        self.supports_circuit_control_flow = True
        self.handles_circuit_transpilation = True
        self.configuration_path = resolve_configuration_path(
            platform=platform, configuration_path=configuration_path,
        )
        self.platform = platform
        self.cz_macro = cz_macro
        self._physical_qubits = names
        self.machine = load_machine(self.configuration_path)
        self._qiskit_backend = create_qiskit_backend(self.machine, cz_macro=cz_macro)
        mapping = self._qiskit_backend.qubit_dict
        missing = [name for name in names if name not in mapping]
        if missing:
            raise ValueError(f"Physical qubits absent from the QM backend's active qubits: {missing}")
        self._physical_indices = tuple(mapping[name] for name in names)
        if len(set(self._physical_indices)) != len(names):
            raise ValueError("physical_qubits must resolve to distinct backend qubit indices")

    @property
    def physical_qubits(self):
        """User-supplied names; position i specifies logical qubit i."""
        return self._physical_qubits

    @property
    def physical_indices(self):
        """Corresponding indices from the underlying backend's qubit_dict."""
        return self._physical_indices

    @property
    def qiskit_backend(self):
        """The configured downstream backend; construction does not run a job."""
        return self._qiskit_backend

    @property
    def qubits(self):
        """All active physical qubit names exposed by the downstream backend."""
        return list(self._qiskit_backend.qubit_dict)

    def prepare_circuit(self, circuit, *, preflight=True):
        """Return inspectable conversion/transpilation/QUA stages without execution."""
        from .pipeline import prepare_circuit

        return prepare_circuit(self, circuit, preflight=preflight)

    def execute_circuit(self, circuit, initial_state=None, nshots=1000):
        """Prepare and execute one circuit, retaining final and feedback outcomes."""
        if initial_state is not None:
            raise ValueError("QM execution does not accept simulator initial_state; prepare it with gates")
        if isinstance(nshots, bool) or not isinstance(nshots, Integral) or nshots <= 0:
            raise ValueError("nshots must be a positive integer")
        if getattr(circuit, "compiled", None):
            raise ValueError("QM execution requires an uncompiled Qibo circuit")
        prepared = self.prepare_circuit(circuit)
        result = self._execute_prepared(prepared, nshots=int(nshots))
        circuit._final_state = result
        return result

    def _execute_prepared(self, prepared, *, nshots):
        from .results import decode_result

        job = self.qiskit_backend.run(prepared.native, shots=nshots, memory=True)
        return decode_result(prepared, job.result(), backend=self, job=job, nshots=nshots)

    def execute_circuits(self, circuits, initial_states=None, nshots=1000):
        raise NotImplementedError("QM circuit execution is not implemented yet")

    def execute_circuit_repeated(self, circuit, initial_state=None, nshots=1000):
        raise NotImplementedError("QM circuit execution is not implemented yet")
