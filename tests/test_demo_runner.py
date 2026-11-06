"""Check runnable examples against the original circuits; never execute hardware."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import socket

from qibo.backends import _Global

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
if not EXAMPLES.exists():
    EXAMPLES = EXAMPLES.with_name("EO_examples")
sys.path.insert(0, str(EXAMPLES))
import hardware_demos
from demo_circuits import DEMOS
from test_pipeline import load_demo_builder


class DemoRunnerTests(unittest.TestCase):
    def setUp(self):
        self.previous = _Global._backend, _Global._transpiler

    def tearDown(self):
        _Global._backend, _Global._transpiler = self.previous

    def test_exact_qasm_equivalence_to_original_demos(self):
        fallback = Path(__file__).resolve().parents[2] / "CQT-conditional-operations/nqch_scripts"
        source = Path(os.environ.get("QM_TEST_DEMOS", fallback))
        for name, demo in DEMOS.items():
            with self.subTest(demo=name):
                reference = load_demo_builder(source / demo.reference_script,
                                              demo.reference_builder, demo.physical_qubits)()
                actual = demo.builder()
                self.assertEqual(actual.to_qasm3(qiskit_compatible=True, reuse_registers=False),
                                 reference.to_qasm3(qiskit_compatible=True, reuse_registers=False))

    def test_execution_requires_user_submitted_slurm_job(self):
        with patch.dict(os.environ, {"SLURM_JOB_ID": ""}), \
             patch.object(hardware_demos.qibo, "set_backend") as select:
            with self.assertRaises(SystemExit):
                hardware_demos.main(["--demo", "reset", "--execute"])
            select.assert_not_called()

    def test_nonpositive_shots_rejected(self):
        with self.assertRaises(SystemExit):
            hardware_demos.main(["--demo", "reset", "--shots", "0"])

    def test_repetition_metric_includes_both_codewords(self):
        result = Mock()
        result.nshots = 8
        result.register_frequencies.return_value = {"result": {"000": 3, "111": 4, "101": 1}}
        metrics = hardware_demos.analysis_metrics("repetition", result)
        self.assertEqual(metrics["codeword_count"], 7)
        self.assertEqual(metrics["codeword_fraction"], 7 / 8)

    def test_mocked_execution_runner_saves_complete_results(self):
        from qm_backend.pipeline import QUAPreflight
        from qm_backend.results import QMResult
        from result_fixtures import qiskit_result
        from test_results import fake_backend

        backend = fake_backend(1)
        backend._physical_qubits = ("q5",)
        backend.qiskit_backend.qubit_dict = {"q5": 0}
        _Global._backend = backend
        job = Mock()
        job.job_id.return_value = "synthetic-job"
        backend.qiskit_backend.run = Mock(return_value=job)
        job.result.side_effect = lambda: qiskit_result(
            backend.qiskit_backend.run.call_args.args[0], ["001", "000"])
        preflight = QUAPreflight(object(), "# synthetic QUA for runner I/O test\n", ("branch1", "branch2"))
        blocked = Mock(side_effect=AssertionError("No network connections permitted"))
        with tempfile.TemporaryDirectory() as folder, \
             patch.dict(os.environ, {"SLURM_JOB_ID": "mocked-job"}), \
             patch.object(socket.socket, "connect", blocked), \
             patch.object(socket.socket, "connect_ex", blocked), \
             patch.object(socket, "create_connection", blocked), \
             patch.object(hardware_demos.qibo, "set_backend"), \
             patch.object(hardware_demos.qibo, "get_backend", return_value=backend), \
             patch.object(hardware_demos, "provenance", return_value={"test": "synthetic"}), \
             patch("qm_backend.pipeline._preflight", return_value=preflight):
            output = Path(folder) / "mocked-run"
            hardware_demos.main(["--demo", "reset", "--shots", "2", "--execute",
                                 "--output-dir", str(output)])
            summary = json.loads((output / "summary.json").read_text())
            loaded = QMResult.load(str(output / "result.npy"))
            self.assertEqual(summary["status"], "completed")
            self.assertEqual(summary["qm_job_id"], "synthetic-job")
            self.assertEqual(summary["metrics"]["zero_after_second_reset"], 2)
            self.assertEqual(loaded.register_frequencies()["after_reset"], {"0": 2})
            self.assertEqual(sum(loaded.joint_frequencies().values()), 2)
            backend.qiskit_backend.run.assert_called_once()
            blocked.assert_not_called()


@unittest.skipUnless(os.environ.get("QM_TEST_CONFIGURATION"), "Requires explicit sinq20 configuration")
class OfflineRunnerTests(unittest.TestCase):
    def test_four_offline_cli_runs_save_reviewable_artifacts(self):
        previous = _Global._backend, _Global._transpiler
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("QM_VALIDATION_OUTPUT", temporary))
            try:
                for name, demo in DEMOS.items():
                    with self.subTest(demo=name):
                        folder = root / name
                        hardware_demos.main([
                            "--demo", name, "--output-dir", str(folder),
                            "--configuration-path", os.environ["QM_TEST_CONFIGURATION"],
                        ])
                        report = json.loads((folder / "validation.json").read_text())
                        self.assertEqual(report["status"], "offline_checks_passed")
                        self.assertEqual(report["mode"], "offline")
                        self.assertEqual(report["shots"], demo.shots)
                        self.assertEqual(report["registers"], [list(r) for r in demo.registers])
                        self.assertEqual(len(report["dynamic_qua_branches"]), demo.branches)
                        for filename in ["circuit.qasm3", "imported.txt", "placed.txt", "native.txt", "preflight_qua.py"]:
                            self.assertTrue((folder / filename).is_file())
                        self.assertFalse((folder / "result.npy").exists())
                        self.assertFalse((folder / "summary.json").exists())
                        self.assertIsNone(_Global.backend().qiskit_backend._qmm)
                        self.assertIsNone(_Global.backend().qiskit_backend._qm)
            finally:
                _Global._backend, _Global._transpiler = previous
