"""Setup/discovery checks only; no hardware execution or compiler calls."""

import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import qibo
from qibo.backends import _Global

from qm_backend import MetaBackend, QMBackend
from qm_backend.setup import create_qiskit_backend, load_machine, resolve_configuration_path


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.original_backend = _Global._backend
        self.original_transpiler = _Global._transpiler
        self.machine = SimpleNamespace()
        self.downstream = SimpleNamespace(qubit_dict={"q5": 4, "q15": 17, "q19": 19})
        self.loader = patch("qm_backend.backend.load_machine", return_value=self.machine)
        self.builder = patch("qm_backend.backend.create_qiskit_backend", return_value=self.downstream)
        self.loader.start()
        self.builder.start()
        self.addCleanup(self.loader.stop)
        self.addCleanup(self.builder.stop)

    def tearDown(self):
        _Global._backend = self.original_backend
        _Global._transpiler = self.original_transpiler

    def select(self, **kwargs):
        options = dict(configuration_path="/unused/test-config", physical_qubits=("q15", "q19"))
        options.update(kwargs)
        qibo.set_backend("qm-backend", **options)
        return qibo.get_backend()

    def test_qibo_discovery_and_logical_order(self):
        backend = self.select()
        self.assertIs(type(backend), QMBackend)
        self.assertEqual(backend.name, "qm-backend")
        self.assertEqual(backend.physical_qubits, ("q15", "q19"))
        self.assertEqual(backend.physical_indices, (17, 19))
        self.assertIs(backend.qiskit_backend, self.downstream)
        reverse = self.select(physical_qubits=["q19", "q15"])
        self.assertEqual(reverse.physical_indices, (19, 17))

    def test_placement_validation(self):
        for placement in [(), ("q15", "q15"), ("q15", ""), ("q15", 19), ("q99",)]:
            with self.subTest(placement=placement), self.assertRaises(ValueError):
                self.select(physical_qubits=placement)
        for placement in ["q15", {0: "q15"}]:
            with self.subTest(placement=placement), self.assertRaises(TypeError):
                self.select(physical_qubits=placement)

    def test_noninjective_backend_mapping_rejected(self):
        self.downstream.qubit_dict["q19"] = 17
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.select()

    def test_platform_and_explicit_path_are_mutually_exclusive(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            self.select(platform="sinq20")

    def test_named_platform_selects_our_backend(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sinq20"
            path.mkdir()
            with patch.dict(os.environ, {"QM_BACKEND_PLATFORMS": folder}):
                backend = self.select(configuration_path=None, platform="sinq20")
            self.assertIs(type(backend), QMBackend)
            self.assertEqual(backend.configuration_path, path.resolve())
            self.assertEqual(backend.platform, "sinq20")
            self.assertIs(backend.qiskit_backend, self.downstream)

    def test_execution_does_not_fall_back_to_numpy(self):
        backend = self.select()
        circuit = qibo.Circuit(1)
        with patch.object(backend, "prepare_circuit", return_value=object()) as prepare:
            with patch.object(backend, "_execute_prepared", return_value=object()) as execute:
                self.assertIs(backend.execute_circuit(circuit), execute.return_value)
            prepare.assert_called_once_with(circuit)
        for method, argument in [(backend.execute_circuits, [circuit]),
                                 (backend.execute_circuit_repeated, circuit)]:
            with self.subTest(method=method.__name__), self.assertRaises(NotImplementedError):
                method(argument)


class PlatformLookupTests(unittest.TestCase):
    def test_explicit_path_does_not_require_lookup_setting(self):
        with patch.dict(os.environ, {"QM_BACKEND_PLATFORMS": ""}):
            self.assertEqual(resolve_configuration_path(configuration_path="/explicit/config"),
                             Path("/explicit/config").resolve())

    def test_missing_selection_or_lookup_setting(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            resolve_configuration_path()
        with patch.dict(os.environ, {"QM_BACKEND_PLATFORMS": ""}):
            with self.assertRaisesRegex(RuntimeError, "QM_BACKEND_PLATFORMS"):
                resolve_configuration_path(platform="sinq20")

    def test_unknown_name_and_invalid_name(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"QM_BACKEND_PLATFORMS": folder}):
            with self.assertRaisesRegex(FileNotFoundError, "missing"):
                resolve_configuration_path(platform="missing")
            for name in ("", " ", ".", "..", "../sinq20", "/sinq20", "a/b", "a\\b"):
                with self.subTest(platform=name), self.assertRaises(ValueError):
                    resolve_configuration_path(platform=name)
            with self.assertRaises(TypeError):
                resolve_configuration_path(platform=object())

    def test_named_lookup_uses_existing_configuration_file_checks(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {"QM_BACKEND_PLATFORMS": folder}):
            path = Path(folder) / "sinq20"
            path.mkdir()
            resolved = resolve_configuration_path(platform="sinq20")
            with self.assertRaisesRegex(FileNotFoundError, "state.json"):
                load_machine(resolved)
            (path / "state.json").write_text("{}")
            with self.assertRaisesRegex(FileNotFoundError, "wiring.json"):
                load_machine(resolved)


class ConfigurationTests(unittest.TestCase):
    def test_loads_state_and_wiring_without_saving(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state.json"
            wiring = root / "wiring.json"
            state.write_text("{}")
            payload = {"wiring": {"example": "wire"}, "network": {"example": "network"}}
            wiring.write_text(json.dumps(payload))
            before = (state.read_bytes(), wiring.read_bytes())
            machine = SimpleNamespace()
            loader = unittest.mock.Mock(return_value=machine)
            module = SimpleNamespace(Quam=SimpleNamespace(load=loader))
            with patch.dict(sys.modules, {"quam_config": module}):
                self.assertIs(load_machine(root), machine)
            loader.assert_called_once_with(filepath_or_dict=state)
            self.assertEqual(machine.wiring, payload["wiring"])
            self.assertEqual(machine.network, payload["network"])
            self.assertEqual(before, (state.read_bytes(), wiring.read_bytes()))

    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(FileNotFoundError, "state.json"):
                load_machine(Path(folder))

    def test_missing_network_object(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "state.json").write_text("{}")
            (root / "wiring.json").write_text('{"wiring": {}}')
            with self.assertRaisesRegex(ValueError, "network"):
                load_machine(root)

    def test_missing_cz_macro(self):
        machine = SimpleNamespace(qubit_pairs={"q15-q19": SimpleNamespace(macros={})})
        with self.assertRaisesRegex(ValueError, "cz_flattop"):
            create_qiskit_backend(machine, cz_macro="cz_flattop")


@unittest.skipUnless(os.environ.get("QM_TEST_CONFIGURATION"), "Requires explicit site configuration")
class Sinq20SetupTests(unittest.TestCase):
    def test_real_configuration_offline(self):
        def block(*args, **kwargs):
            raise AssertionError("Setup attempted a network connection")

        original_backend, original_transpiler = _Global._backend, _Global._transpiler
        root = Path(os.environ["QM_TEST_CONFIGURATION"])
        before = {name: (root / name).read_bytes() for name in ("state.json", "wiring.json")}
        try:
            with patch.object(socket.socket, "connect", block), \
                 patch.object(socket.socket, "connect_ex", block), \
                 patch.object(socket, "create_connection", block):
                qibo.set_backend("qm-backend", configuration_path=root,
                                 physical_qubits=("q15", "q19"))
                backend = qibo.get_backend()
                self.assertIs(type(backend), QMBackend)
                downstream = backend.qiskit_backend
                self.assertIsNone(downstream._qmm)
                self.assertIsNone(downstream._qm)
                self.assertEqual(backend.physical_indices,
                                 tuple(downstream.qubit_dict[n] for n in ("q15", "q19")))
                for qubit in backend.machine.active_qubits:
                    self.assertTrue({"x", "sx", "rz", "z", "gpi2", "measure", "reset"} <= set(qubit.macros))
                for pair in backend.machine.qubit_pairs.values():
                    self.assertIs(pair.macros["cz"], pair.macros["cz_flattop"])
                self.assertTrue(downstream.target.instruction_supported(
                    operation_name="cz", qargs=backend.physical_indices))
                self.assertFalse(any(name == "qibo_qm_provider" or name.startswith("qibo_qm_provider.")
                                     for name in sys.modules))
                print(f"Offline sinq20 setup: q15/q19 -> {backend.physical_indices}; "
                      f"active qubits={len(backend.qubits)}; no QM connection")
        finally:
            _Global._backend, _Global._transpiler = original_backend, original_transpiler
        self.assertEqual(before, {name: (root / name).read_bytes() for name in before})
