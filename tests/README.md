# Offline setup and pipeline checks

Run in the dedicated server environment from the qm-backend source directory:

```bash
../.venv/bin/python -B -m unittest discover -s tests -v
```

Setup tests use temporary fixture files and mocked downstream construction;
pipeline tests use Qiskit's local GenericBackendV2 target. The real-configuration
setup test is opt-in and loads sinq20 without running a circuit:

```bash
QM_TEST_CONFIGURATION=/mnt/scratch/qibolab_platforms_nqch/sinq20 \
  ../.venv/bin/python -B -m unittest discover -s tests -v
```

The real-configuration test blocks socket connections, checks that downstream
`_qmm`/`_qm` remain None, checks macros and physical indices, checks that the
original Qibo provider is not imported, and verifies unchanged state/wiring
bytes. It restores Qibo's global backend/transpiler after the check.

On 6 November 2026 all 10 tests passed in the isolated server environment,
including q15/q19 mapping to (17, 19) among 20 active qubits. Existing QuAM CZ
duration-reference warnings and the downstream Qiskit control-flow mapping
warning were emitted. No hardware connection, circuit compilation or job
submission was performed. The server log is
`/mnt/home/nqch-deploy/test-qm-backend/step4-tests.log`.

## Step 5: circuit preparation and QUA compilation

To also check the four existing hardware-demo circuits:

```bash
QM_TEST_CONFIGURATION=/mnt/scratch/qibolab_platforms_nqch/sinq20 \
QM_TEST_DEMOS=/mnt/home/nqch-deploy/test_qm_run \
  ../.venv/bin/python -B -m unittest discover -s tests -v
```

Tests read only the circuit-builder function AST from each reference script;
they do not import the scripts, call their main functions or execute their
hardware submission code. Socket connections and downstream `run` are blocked.
The builders' Qibo export is unchanged after preparation. All 17 tests passed
on 6 November, including these four offline compilations:

| Demo | Resolved physical indices | Dynamic QUA branches |
| --- | --- | --- |
| `4_fast_reset.py` | (2,) | 2 |
| `5_teleportation.py` | (17, 19, 2) | 1 |
| `6_quantum_teleportation.py` | (19, 17, 10) | 2 |
| `7_repetition.py` | (8, 2, 10, 17, 19) | 3 |

The repetition check also retains syndrome comparisons 1, 3, 2, corresponding
to the Qibo case strings 10, 11, 01. Other checks exercise invalid placement,
non-native gates in branches, valid DAG reordering, rejected constant-False
QUA conditions and missing QUA outputs. Step 7 extends preparation to preserve
existing connection handles, enabling sequential reuse of the same backend.
The QUA string checks mirror the demos and do not prove arbitrary program
semantics. Existing downstream warnings remain present. Server log:
`/mnt/home/nqch-deploy/test-qm-backend/step5-tests.log`.

## Step 6: local Qibo entry point

All CQT-qibo changes were authored and tested in the Mac checkout. Elis later
pushed/pulled them; the server was verified at commit `e475bc635`. Local dispatch tests use the actual fork and
actual QASM 3 import/Qiskit transpilation; the QUA compiler and pending hardware
stage are mocked, so no QM installation or hardware access is needed.

From the local forks-CQT-S14 workspace:

```bash
PYTHONPATH="$PWD/qm-backend/src" .venv_conditional_operations/bin/python -B \
  -m unittest discover -s qm-backend/tests -p test_execution_entry.py -v
```

All four tests passed on 6 November. They cover normal `circuit(...)` dispatch
for both IfElse and Switch, skipping an explicitly installed global transpiler,
forwarding shots to the execution stage and input validation. At step 6 execution
stopped at a placeholder; step 7 replaces it with delegation tested through mocks.
The existing local conditional-operations environment
has the QASM 3 importer; the Qibo development environment alone does not.

Qibo regression commands, also from that workspace:

```bash
CQT-qibo/.venv/bin/python -B -m pytest -o addopts='' \
  CQT-qibo/tests/test_models_circuit_backend_dispatch.py \
  CQT-qibo/tests/test_gates_condition.py \
  CQT-qibo/tests/test_backends_global.py -q

CQT-qibo/.venv/bin/python -B -m pytest -o addopts='' \
  CQT-qibo/tests/test_models_circuit_execution.py \
  CQT-qibo/tests/test_models_circuit_features.py -q
```

Results: 84 passed; then 65 passed and 12 skipped. The seven new Qibo dispatch
cases include the native conditional-gate restriction, other backends retaining
global transpilation, and preventing a compiled simulator executor from running
after selecting a hardware adapter that owns transpilation.

## Step 7: mocked execution and measurement results

Run the same site-enabled suite above to include execution/result tests. They
compile the four real demo circuits to QUA, call the adapter through ordinary
`circuit(...)`, and substitute a mocked downstream `run`/job with synthetic
Qiskit result containers. No actual QM submission occurs; socket connections
remain blocked in site tests. The old demo scripts are read only for builders.

Coverage includes final Qibo samples/frequencies/probabilities, all feedback
registers, joint distributions, repeated measurements on one qubit, asymmetric
multi-bit strings, exporter-renamed registers, non-sorted measurement qubits,
and actual Qiskit BitArray joining. Counts and per-shot memory must agree.
Unsuccessful, incomplete or mismatched results are rejected. Serialization
round trips preserve history, and repeated execution does not mutate older
results. Preparation must preserve existing connection identities and reject
an unexpected new connection during offline compilation.

All 32 tests pass in the isolated server environment on 6 November. The four
mocked execution cases use 4 synthetic shots each; those distributions are
decoder fixtures, not measured device performance. No new CQT-qibo changes or
environment dependency changes are needed for step 7. The server log is
`/mnt/home/nqch-deploy/test-qm-backend/step7-tests.log`.

Local result checks (no QM package required) can also run with:

```bash
PYTHONPATH="$PWD/qm-backend/src" .venv_conditional_operations/bin/python -B \
  -m unittest discover -s qm-backend/tests -p test_results.py -v
```

## Step 8: runnable demonstrations and submission preparation

`test_demo_runner.py` checks exact QASM equivalence of all four new standalone
builders to the original scripts, refuses execution outside a user-submitted
Slurm job, validates shot input and the repetition metric, and tests full
result/summary saving using a mocked job. Its opt-in site test invokes each CLI
demo in default offline mode and saves inspectable QASM, circuit drawings, QUA
and JSON validation reports. No raw legacy script is imported or executed.

The full suite contains 38 tests. For persistent offline artifacts, add a new
empty destination root to the site-enabled test command:

```bash
QM_TEST_CONFIGURATION=/mnt/scratch/qibolab_platforms_nqch/sinq20 \
QM_TEST_DEMOS=/mnt/home/nqch-deploy/test_qm_run \
QM_VALIDATION_OUTPUT=/absolute/new/validation/root \
  ../.venv/bin/python -B -m unittest discover -s tests -v
```

The runner refuses to overwrite an existing demo artifact directory. See
[the offline validation record](../examples/OFFLINE_VALIDATION.md) for the
recorded review and artifact locations.
The four Slurm command strings were checked with shell parsing only; no sbatch
command, including a dry-run submission, was executed.
