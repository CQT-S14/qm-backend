"""Shot order, temporal measurements and bit order through the Qibo result API."""

from contextlib import ExitStack
import os
from pathlib import Path
import socket
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from qibo import Circuit, gates
from qibo.backends import _Global
from qibo.result import MeasurementOutcomes
from qiskit.providers.fake_provider import GenericBackendV2

from qm_backend import QMBackend
from qm_backend.results import QMResult, decode_result
from result_fixtures import qiskit_result


def fake_backend(qubits):
    target = GenericBackendV2(num_qubits=max(2, qubits),
                              basis_gates=["id", "rz", "sx", "x", "cz"], control_flow=True)
    target.qubit_dict = {f"q{i}": i for i in range(qubits)}
    target._qmm = target._qm = None
    target.run = Mock(side_effect=AssertionError("An execution mock is required"))
    with patch("qm_backend.backend.load_machine", return_value=SimpleNamespace()), \
         patch("qm_backend.backend.create_qiskit_backend", return_value=target):
        return QMBackend(configuration_path="/unused", physical_qubits=tuple(target.qubit_dict))


class ResultTests(unittest.TestCase):
    def test_installed_provider_bitarray_join_convention(self):
        from qiskit.primitives.containers import BitArray, DataBin, SamplerPubResult

        joined = SamplerPubResult(DataBin(
            syndrome=BitArray.from_samples(["01"], num_bits=2),
            result=BitArray.from_samples(["100"], num_bits=3),
        )).join_data()
        self.assertEqual(joined.get_bitstrings(), ["10001"])

    def execute(self, backend, circuit, memory):
        job = Mock()
        job.job_id.return_value = "synthetic-job"
        backend.qiskit_backend.run = Mock(return_value=job)
        job.result.side_effect = lambda: qiskit_result(backend.qiskit_backend.run.call_args.args[0], memory)
        with patch("qm_backend.pipeline._preflight", return_value=object()):
            result = backend.execute_circuit(circuit, nshots=len(memory))
        self.assertEqual(backend.qiskit_backend.run.call_args.kwargs,
                         {"shots": len(memory), "memory": True})
        return result

    def test_reset_history_same_qubit_and_final_qibo_interface(self):
        backend = fake_backend(1)
        circuit = Circuit(1)
        before = circuit.add(gates.M(0, collapse=True, register_name="before"))
        circuit.add(gates.IfElse(before.is_one(), then_do=gates.X(0)))
        middle = circuit.add(gates.M(0, collapse=True, register_name="middle"))
        circuit.add(gates.IfElse(middle.is_one(), then_do=gates.X(0)))
        circuit.add(gates.M(0, register_name="after"))
        result = self.execute(backend, circuit, ["001", "010", "111", "000"])
        self.assertIsInstance(result, MeasurementOutcomes)
        self.assertEqual(result.frequencies(), {"0": 3, "1": 1})
        self.assertEqual(result.frequencies(registers=True), {"after": {"0": 3, "1": 1}})
        self.assertEqual(result.register_names, ("before", "middle", "after"))
        np.testing.assert_array_equal(result.register_samples()["before"].ravel(), [1, 0, 1, 0])
        np.testing.assert_array_equal(result.register_samples()["middle"].ravel(), [0, 1, 1, 0])
        np.testing.assert_array_equal(before.samples().ravel(), [1, 0, 1, 0])
        self.assertEqual(result.joint_frequencies(("before", "middle")),
                         {"1 0": 1, "0 1": 1, "1 1": 1, "0 0": 1})
        np.testing.assert_allclose(result.probabilities(), [.75, .25])
        self.assertIs(circuit.final_state, result)

    def test_asymmetric_multibit_registers_and_switch_cases(self):
        backend = fake_backend(5)
        circuit = Circuit(5)
        syndrome = circuit.add(gates.M(1, 3, collapse=True, register_name="syndrome"))
        circuit.add(gates.Switch(syndrome).case("10", gates.X(0)).case("01", gates.X(4)).default([]))
        circuit.add(gates.M(0, 2, 4, register_name="result"))
        result = self.execute(backend, circuit, ["10001", "01110"])
        self.assertEqual(result.joint_frequencies(), {"10 001": 1, "01 110": 1})
        self.assertEqual(result.frequencies(), {"001": 1, "110": 1})
        self.assertEqual(result.register_frequencies(binary=False)["syndrome"], {2: 1, 1: 1})
        np.testing.assert_allclose(result.probabilities([4, 0]), [0, .5, .5, 0])
        with self.assertRaises(ValueError):
            result.probabilities([1])

    def test_exporter_renamed_registers_preserved(self):
        backend = fake_backend(1)
        circuit = Circuit(1)
        circuit.add(gates.M(0, collapse=True, register_name="read"))
        circuit.add(gates.M(0, register_name="read"))
        result = self.execute(backend, circuit, ["01"])
        self.assertEqual(result.register_names, ("read_1", "read"))
        self.assertEqual(result.register_frequencies(), {"read_1": {"1": 1}, "read": {"0": 1}})

    def test_unsorted_measurement_qubits_follow_exporter_order(self):
        backend = fake_backend(3)
        circuit = Circuit(3)
        measured = circuit.add(gates.M(2, 0, collapse=True, register_name="feedback"))
        circuit.add(gates.IfElse(measured.equals("10"), then_do=gates.X(1)))
        circuit.add(gates.M(2, 0, register_name="result"))
        result = self.execute(backend, circuit, ["1001"])
        self.assertEqual(result.register_qubits, {"feedback": (0, 2), "result": (2, 0)})
        self.assertEqual(result.joint_frequencies(), {"10 01": 1})
        np.testing.assert_allclose(result.probabilities([0, 2]), [0, 0, 1, 0])

    def test_repeated_execution_keeps_previous_results_and_reuses_connections(self):
        backend = fake_backend(1)
        circuit = Circuit(1)
        handle = circuit.add(gates.M(0, register_name="result"))
        first = self.execute(backend, circuit, ["0", "1"])
        qmm, qm = object(), object()
        backend.qiskit_backend._qmm, backend.qiskit_backend._qm = qmm, qm
        second = self.execute(backend, circuit, ["1", "1"])
        self.assertEqual(first.frequencies(), {"0": 1, "1": 1})
        self.assertEqual(second.frequencies(), {"1": 2})
        np.testing.assert_array_equal(handle.samples(), [[1], [1]])
        self.assertIs(backend.qiskit_backend._qm, qm)

    def test_serialization_retains_feedback_and_joint_counts(self):
        backend = fake_backend(1)
        circuit = Circuit(1)
        circuit.add(gates.M(0, collapse=True, register_name="before"))
        circuit.add(gates.M(0, register_name="after"))
        result = self.execute(backend, circuit, ["01", "10"])
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "result.npy")
            result.dump(path)
            loaded = QMResult.load(path)
        self.assertEqual(result.joint_frequencies(), loaded.joint_frequencies())
        self.assertEqual(result.frequencies(), loaded.frequencies())
        self.assertEqual(result.qm_job_id, loaded.qm_job_id)
        self.assertIsNone(loaded.qm_job)

    def test_failed_incomplete_or_inconsistent_results_rejected(self):
        backend = fake_backend(1)
        circuit = Circuit(1)
        circuit.add(gates.M(0, register_name="result"))
        prepared = backend.prepare_circuit(circuit, preflight=False)
        job = Mock()
        mutations = [
            lambda r: setattr(r, "success", False),
            lambda r: setattr(r.results[0], "shots", 5),
            lambda r: setattr(r.results[0].data, "memory", ["0"]),
            lambda r: setattr(r.results[0].data, "counts", {"1": 2}),
            lambda r: setattr(r.results[0], "header", {"creg_sizes": [["wrong", 1]]}),
        ]
        for mutate in mutations:
            raw = qiskit_result(prepared.native, ["0", "1"])
            mutate(raw)
            with self.subTest(mutation=mutate), self.assertRaises(RuntimeError):
                decode_result(prepared, raw, backend=backend, job=job, nshots=2)
        raw = qiskit_result(prepared.native, ["0", "1"])
        from qiskit.result.models import ExperimentResultData

        raw.results[0].data = ExperimentResultData(counts={"0": 1, "1": 1})
        with self.assertRaisesRegex(RuntimeError, "per-shot memory"):
            decode_result(prepared, raw, backend=backend, job=job, nshots=2)

    def test_readout_noise_rejected_before_execution(self):
        backend = fake_backend(1)
        circuit = Circuit(1)
        circuit.add(gates.M(0, p0=.1))
        with self.assertRaisesRegex(ValueError, "bit-flip"):
            backend.execute_circuit(circuit)
        backend.qiskit_backend.run.assert_not_called()


@unittest.skipUnless(os.environ.get("QM_TEST_CONFIGURATION") and os.environ.get("QM_TEST_DEMOS"),
                     "Requires site configuration and demo sources")
class Sinq20ExecutionTests(unittest.TestCase):
    def test_demo_execution_path_with_mocked_hardware_and_real_compilation(self):
        from test_pipeline import load_demo_builder

        def block(*args, **kwargs):
            raise AssertionError("Test attempted a network connection")

        demos = [
            ("4_fast_reset.py", "build_fast_reset", ("q5",), ["001", "010", "000", "111"]),
            ("5_teleportation.py", "build_teleportation", ("q15", "q19", "q5"), ["001", "010", "100", "111"]),
            ("6_quantum_teleportation.py", "build_teleportation", ("q19", "q15", "q10"), ["001", "010", "100", "111"]),
            ("7_repetition.py", "build_repetition", ("q4", "q5", "q10", "q15", "q19"),
             ["00000", "11101", "00011", "11110"]),
        ]
        previous = _Global._backend, _Global._transpiler
        try:
            for filename, function, placement, memory in demos:
                with self.subTest(demo=filename), ExitStack() as stack:
                    stack.enter_context(patch.object(socket.socket, "connect", block))
                    stack.enter_context(patch.object(socket.socket, "connect_ex", block))
                    stack.enter_context(patch.object(socket, "create_connection", block))
                    backend = QMBackend(configuration_path=os.environ["QM_TEST_CONFIGURATION"], physical_qubits=placement)
                    _Global._backend = backend
                    _Global._transpiler = Mock(side_effect=block)
                    job = Mock()
                    job.job_id.return_value = "mocked-no-hardware"
                    run = stack.enter_context(patch.object(backend.qiskit_backend, "run", return_value=job))
                    job.result.side_effect = lambda: qiskit_result(run.call_args.args[0], memory)
                    circuit = load_demo_builder(Path(os.environ["QM_TEST_DEMOS"]) / filename, function, placement)()
                    result = circuit(nshots=4)
                    self.assertIsInstance(result, MeasurementOutcomes)
                    self.assertEqual(result.nshots, 4)
                    self.assertEqual(sum(result.joint_frequencies().values()), 4)
                    self.assertEqual(sum(result.frequencies().values()), 4)
                    self.assertIsNone(backend.qiskit_backend._qm)
                    print(f"Mocked execution OK: {filename}; joint={dict(result.joint_frequencies())}")
        finally:
            _Global._backend, _Global._transpiler = previous
