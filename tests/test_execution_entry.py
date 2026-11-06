"""Ordinary Qibo dispatch through real QASM/Qiskit preparation, without QM."""

from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import qibo
from qibo import Circuit, gates
from qibo.backends import _Global
from qiskit.providers.fake_provider import GenericBackendV2


class ExecutionEntryTests(unittest.TestCase):
    def setUp(self):
        self.previous = _Global._backend, _Global._transpiler
        downstream = GenericBackendV2(
            num_qubits=2, basis_gates=["id", "rz", "sx", "x", "cz"], control_flow=True,
        )
        downstream.qubit_dict = {"q15": 1, "q19": 0}
        downstream._qmm = downstream._qm = None
        downstream.run = Mock(side_effect=AssertionError("Must not execute"))
        with patch("qm_backend.backend.load_machine", return_value=SimpleNamespace()), \
             patch("qm_backend.backend.create_qiskit_backend", return_value=downstream):
            qibo.set_backend("qm-backend", configuration_path="/unused", physical_qubits=("q15", "q19"))
        self.backend = qibo.get_backend()
        # Ensures even an explicitly supplied global transpiler is bypassed.
        self.global_transpiler = Mock(side_effect=AssertionError("Global transpiler was called"))
        qibo.set_transpiler(self.global_transpiler)

    def tearDown(self):
        _Global._backend, _Global._transpiler = self.previous

    def circuit(self, switch=False):
        circuit = Circuit(2)
        circuit.add(gates.H(0))
        feedback = circuit.add(gates.M(0, collapse=True, register_name="feedback"))
        operation = (gates.Switch(feedback).case(1, gates.X(1)).default([]) if switch
                     else gates.IfElse(feedback.is_one(), then_do=gates.X(1)))
        circuit.add(operation)
        circuit.add(gates.M(1, register_name="result"))
        return circuit

    def test_normal_call_reaches_real_preparation_for_both_operators(self):
        from qm_backend.pipeline import PreparedCircuit

        for switch in (False, True):
            with self.subTest(switch=switch), \
                 patch("qm_backend.pipeline._preflight", return_value=object()) as preflight, \
                 patch.object(self.backend, "_execute_prepared", return_value=object()) as pending_execution:
                circuit = self.circuit(switch)
                qasm_before = circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False)
                result = circuit(nshots=37)
                self.assertIs(result, pending_execution.return_value)
                prepared = pending_execution.call_args.args[0]
                self.assertIsInstance(prepared, PreparedCircuit)
                self.assertEqual(pending_execution.call_args.kwargs, {"nshots": 37})
                self.assertEqual(prepared.physical_indices, (1, 0))
                self.assertEqual(prepared.registers, (("feedback", 1), ("result", 1)))
                self.assertIn("if_else", prepared.native.count_ops())
                self.assertEqual(prepared.qasm3, qasm_before)
                self.assertEqual(circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False), qasm_before)
                preflight.assert_called_once()
        self.global_transpiler.assert_not_called()
        self.backend.qiskit_backend.run.assert_not_called()

    def test_hardware_stage_receives_prepared_native_and_memory_option(self):
        raw = object()
        job = Mock()
        job.result.return_value = raw
        self.backend.qiskit_backend.run = Mock(return_value=job)
        with patch("qm_backend.pipeline._preflight", return_value=object()) as preflight, \
             patch("qm_backend.results.decode_result", return_value=object()) as decode:
            circuit = self.circuit()
            result = circuit(nshots=4)
            self.assertIs(result, decode.return_value)
            self.assertIs(circuit.final_state, result)
            self.backend.qiskit_backend.run.assert_called_once()
            self.assertEqual(self.backend.qiskit_backend.run.call_args.kwargs, {"shots": 4, "memory": True})
            self.assertIs(decode.call_args.args[1], raw)
            preflight.assert_called_once()

    def test_invalid_execution_inputs_are_rejected_before_preparation(self):
        circuit = self.circuit()
        with patch.object(self.backend, "prepare_circuit") as prepare:
            for shots in (0, -1, True, 1.2):
                with self.subTest(nshots=shots), self.assertRaisesRegex(ValueError, "nshots"):
                    circuit(nshots=shots)
            with self.assertRaisesRegex(ValueError, "initial_state"):
                circuit(initial_state=[1, 0, 0, 0])
            prepare.assert_not_called()

    def test_direct_backend_execution_uses_the_same_preparation(self):
        circuit = self.circuit()
        with patch.object(self.backend, "prepare_circuit", return_value=object()) as prepare, \
             patch.object(self.backend, "_execute_prepared", return_value=object()) as execute:
            result = self.backend.execute_circuit(circuit, nshots=12)
            self.assertIs(result, execute.return_value)
            prepare.assert_called_once_with(circuit)
            execute.assert_called_once_with(prepare.return_value, nshots=12)
