"""Conversion and offline compiler checks. No execution calls are permitted."""

import ast
from contextlib import ExitStack
import os
from pathlib import Path
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from qibo import Circuit, gates
from qiskit.providers.fake_provider import GenericBackendV2

from qm_backend import QMBackend
from qm_backend.pipeline import _instructions


def feedback_circuit():
    circuit = Circuit(2)
    circuit.add(gates.H(0))
    feedback = circuit.add(gates.M(0, collapse=True, register_name="feedback"))
    circuit.add(gates.IfElse(feedback.is_one(), then_do=gates.X(1), else_do=gates.Z(1)))
    circuit.add(gates.M(1, register_name="result"))
    return circuit


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.downstream = GenericBackendV2(
            num_qubits=3, basis_gates=["id", "rz", "sx", "x", "cz"],
            coupling_map=[(0, 1), (1, 0), (1, 2), (2, 1)], control_flow=True,
        )
        self.downstream.qubit_dict = {"qA": 0, "qB": 1, "qC": 2}
        self.downstream._qmm = self.downstream._qm = None
        self.downstream.run = Mock(side_effect=AssertionError("Execution is forbidden"))
        with patch("qm_backend.backend.load_machine", return_value=SimpleNamespace()), \
             patch("qm_backend.backend.create_qiskit_backend", return_value=self.downstream):
            self.backend = QMBackend(configuration_path="/unused", physical_qubits=("qC", "qA"))

    def test_conditional_conversion_and_branch_gate_translation(self):
        circuit = feedback_circuit()
        original_qasm = circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False)
        prepared = self.backend.prepare_circuit(circuit, preflight=False)
        self.assertEqual(prepared.qasm3, original_qasm)
        self.assertEqual(circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False), original_qasm)
        self.assertEqual(prepared.physical_indices, (2, 0))
        self.assertEqual(prepared.registers, (("feedback", 1), ("result", 1)))
        self.assertIsNone(prepared.preflight)
        operations = list(_instructions(prepared.native))
        self.assertNotIn("h", [op.name for op, _, _ in operations])
        self.assertNotIn("z", [op.name for op, _, _ in operations])
        self.assertEqual(sum(op.name == "if_else" for op, _, _ in operations), 1)
        measured = [(qargs, cargs) for op, qargs, cargs in operations if op.name == "measure"]
        self.assertCountEqual(measured, [((2,), (0,)), ((0,), (1,))])
        self.downstream.run.assert_not_called()

    def test_incorrect_input_and_placement_length(self):
        with self.assertRaises(TypeError):
            self.backend.prepare_circuit(object())
        with self.assertRaisesRegex(ValueError, "logical qubits"):
            self.backend.prepare_circuit(Circuit(1))
        with self.assertRaises(TypeError):
            self.backend.prepare_circuit(feedback_circuit(), preflight="yes")
        with self.assertRaisesRegex(ValueError, "measured circuit"):
            self.backend.prepare_circuit(Circuit(2))

    def test_unavailable_placement_rejected(self):
        circuit = Circuit(2)
        circuit.add(gates.CZ(0, 1))
        circuit.add(gates.M(0, 1))
        # qC and qA are not connected. Routing would need the unselected qB.
        with self.assertRaises((ValueError, RuntimeError)):
            self.backend.prepare_circuit(circuit, preflight=False)

    def test_preflight_outputs_and_false_condition_guard(self):
        compilation = SimpleNamespace(qua_program=object(), outputs=SimpleNamespace(
            table={"feedback": object(), "result": object()}))
        compiler = Mock(return_value=compilation)
        self.downstream.quantum_circuit_to_qua = compiler
        with patch("qm.generate_qua_script", return_value="with if_(feedback[0]):\n    pass"):
            prepared = self.backend.prepare_circuit(feedback_circuit())
        self.assertIs(prepared.preflight.compilation, compilation)
        self.assertEqual(len(prepared.preflight.branch_lines), 1)
        for text, table in [
            ("with if_(False):", {"feedback": 1, "result": 1}),
            ("with if_(feedback[0]):", {"result": 1}),
            ("pass", {"feedback": 1, "result": 1}),
        ]:
            compilation.outputs.table = table
            with self.subTest(text=text, outputs=table), \
                 patch("qm.generate_qua_script", return_value=text), self.assertRaises(RuntimeError):
                self.backend.prepare_circuit(feedback_circuit())
        self.downstream.run.assert_not_called()

    def test_existing_connections_preserved_without_execution(self):
        qmm, qm = object(), object()
        self.downstream._qmm, self.downstream._qm = qmm, qm
        self.backend.prepare_circuit(feedback_circuit(), preflight=False)
        self.assertIs(self.downstream._qmm, qmm)
        self.assertIs(self.downstream._qm, qm)
        self.downstream.run.assert_not_called()

    def test_compiler_must_not_open_a_connection(self):
        def unexpected_open(native):
            self.downstream._qm = object()
            return SimpleNamespace(qua_program=object())

        self.downstream.quantum_circuit_to_qua = unexpected_open
        with patch("qm.generate_qua_script", return_value="pass"):
            with self.assertRaisesRegex(RuntimeError, "opened or replaced"):
                self.backend.prepare_circuit(feedback_circuit())

    def test_independent_measurement_feedback_reordering(self):
        circuit = Circuit(2)
        first = circuit.add(gates.M(0, collapse=True, register_name="first"))
        second = circuit.add(gates.M(1, collapse=True, register_name="second"))
        circuit.add(gates.IfElse(first.is_one(), then_do=gates.X(0)))
        circuit.add(gates.IfElse(second.is_one(), then_do=gates.X(1)))
        circuit.add(gates.M(0, 1, register_name="result"))
        prepared = self.backend.prepare_circuit(circuit, preflight=False)
        self.assertEqual(sum(op.name == "if_else" for op, _, _ in _instructions(prepared.native)), 2)


def load_demo_builder(path, function_name, placement):
    """Read ONLY the known circuit builder AST; never import or run a demo script."""
    tree = ast.parse(path.read_text(), filename=str(path))
    function = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == function_name)
    namespace = {"Circuit": Circuit, "gates": gates, "PHYSICAL_QUBITS": placement}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(path), "exec"), namespace)
    return namespace[function_name]


@unittest.skipUnless(os.environ.get("QM_TEST_CONFIGURATION") and os.environ.get("QM_TEST_DEMOS"),
                     "Requires explicit site configuration and demo source paths")
class Sinq20PipelineTests(unittest.TestCase):
    def test_four_demonstrations_compile_offline(self):
        def block(*args, **kwargs):
            raise AssertionError("Offline preparation attempted a network connection")

        demos = [
            ("4_fast_reset.py", "build_fast_reset", ("q5",),
             (("before_reset", 1), ("before_reset2", 1), ("after_reset", 1)), 2),
            ("5_teleportation.py", "build_teleportation", ("q15", "q19", "q5"),
             (("feedback", 1), ("teleported", 1), ("local", 1)), 1),
            ("6_quantum_teleportation.py", "build_teleportation", ("q19", "q15", "q10"),
             (("feedback_x", 1), ("feedback_z", 1), ("result", 1)), 2),
            ("7_repetition.py", "build_repetition", ("q4", "q5", "q10", "q15", "q19"),
             (("syndrome", 2), ("result", 3)), 3),
        ]
        for filename, function, placement, registers, branches in demos:
            with self.subTest(demo=filename), ExitStack() as stack:
                stack.enter_context(patch.object(socket.socket, "connect", block))
                stack.enter_context(patch.object(socket.socket, "connect_ex", block))
                stack.enter_context(patch.object(socket, "create_connection", block))
                backend = QMBackend(configuration_path=os.environ["QM_TEST_CONFIGURATION"],
                                    physical_qubits=placement)
                stack.enter_context(patch.object(backend.qiskit_backend, "run", side_effect=block))
                circuit = load_demo_builder(Path(os.environ["QM_TEST_DEMOS"]) / filename,
                                            function, placement)()
                original = circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False)
                prepared = backend.prepare_circuit(circuit)
                self.assertEqual(prepared.registers, registers)
                self.assertGreaterEqual(len(prepared.preflight.branch_lines), branches)
                if filename == "7_repetition.py":
                    values = [op.condition[1] for op, _, _ in _instructions(prepared.native)
                              if op.name == "if_else"]
                    self.assertEqual(values, [1, 3, 2])
                self.assertEqual(circuit.to_qasm3(qiskit_compatible=True, reuse_registers=False), original)
                self.assertIsNone(backend.qiskit_backend._qmm)
                self.assertIsNone(backend.qiskit_backend._qm)
                print(f"Offline pipeline OK: {filename}; physical={prepared.physical_indices}; "
                      f"QUA branches={len(prepared.preflight.branch_lines)}; registers={registers}")
