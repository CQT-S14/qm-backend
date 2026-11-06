# qm-backend

Prototype Quantum Machines backend for the CQT-S14 Qibo fork with enabled conditional-operations API. 

## Environment

Development runs on `nqch-deploy`:

| Item | Absolute server path |
| --- | --- |
| Workspace | `/mnt/home/nqch-deploy/test-qm-backend` |
| Python 3.12 environment | `/mnt/home/nqch-deploy/test-qm-backend/.venv` |
| Backend source | `/mnt/home/nqch-deploy/test-qm-backend/qm-backend` |
| Editable Qibo source | `/mnt/home/nqch-deploy/test-qm-backend/CQT-qibo` |

```bash
source /mnt/home/nqch-deploy/test-qm-backend/.venv/bin/activate
```

The full creation procedure is in [environment.md](environment.md). 

## Select and configure

```python
import qibo
from qibo import Circuit, gates

qibo.set_backend(
    "qm-backend",
    platform="sinq20",
    physical_qubits=("q15", "q19"),
)
backend = qibo.get_backend()
```

`physical_qubits` is required and lists physical names in logical-wire order:
logical 0 → q15, logical 1 → q19. Supply exactly one of `platform` or
`configuration_path`. Optional `cz_macro` defaults to `"cz_flattop"`.
Python imports use `qm_backend`; Qibo selection uses `"qm-backend"`.

Here `platform` means **a named QuAM/QM machine configuration**, not a
`qibolab.Platform` object. It does not select the QiboLab execution path.
The backend resolves the name beneath the directory specified by
`QM_BACKEND_PLATFORMS`. On this server, set it before selecting the backend:

```bash
export QM_BACKEND_PLATFORMS=/mnt/scratch/qibolab_platforms_nqch
```

`platform="sinq20"` therefore loads `state.json` and `wiring.json` from
`/mnt/scratch/qibolab_platforms_nqch/sinq20`. The files are read only. No
`platform.py` or QiboLab platform loader is used. Missing settings, unknown
names or missing configuration files raise clear errors.

Alternatively, `configuration_path="/absolute/path/to/configuration"` loads an
explicit directory without requiring the environment variable. Passing it
together with `platform` is rejected.

Selection loads configuration and installs the established macros without
opening a machine connection.

## Prepare offline or execute

```python
circuit = Circuit(2)
circuit.add(gates.H(0))
feedback = circuit.add(gates.M(0, collapse=True, register_name="feedback"))
circuit.add(gates.IfElse(feedback.is_one(), then_do=gates.X(1)))
circuit.add(gates.M(1, register_name="result"))

# Offline: no hardware execution.
prepared = backend.prepare_circuit(circuit)
print(prepared.native)
print(prepared.preflight.branch_lines)
```

Preparation exports QASM 3, imports Qiskit, applies the supplied placement, then
uses the same two optimization-level-0 transpilation calls as the demos.
`prepared` retains the intermediate circuits, QASM, register/measurement mapping
and generated QUA. `preflight=False` skips QUA compilation only. The preflight
checks branches and outputs; it does not prove hardware behavior. Preparation
does not open or replace connections, including when reusing a backend after
an execution. Modifying a prepared circuit invalidates its preflight.

**The following call executes on hardware. Run it only inside a job you submit:**

```python
result = circuit(nshots=1000)
```

Ordinary execution bypasses global Qibo transpilation, prepares/preflights the
circuit, then calls the underlying Qiskit QM backend with `memory=True`.
The returned result contains actual shot records, not simulated samples.

## Read results and make plots

`result` is a `qibo.result.MeasurementOutcomes` subclass:

```python
result.frequencies()                    # Final measurement counts, Qibo order.
result.samples(registers=True)          # Final registers, one row per shot.
result.probabilities()                  # Empirical final-measurement probabilities.

result.register_frequencies()           # ALL named registers, including feedback.
result.register_samples()               # ALL registers, aligned by shot.
result.joint_frequencies(("feedback", "result"))
feedback.samples()                      # Original Qibo measurement handle.
```

Standard Qibo `samples`/`frequencies` methods describe final measurements;
`register_samples`/`register_frequencies` include intermediate reads too.
Repeated measurements of one qubit remain separate events. Named registers
use Qibo bit order, not Qiskit's displayed bitstring order. Joint binary keys
contain register bitstrings separated by spaces, in the requested register order.
This preserves the data needed for reset, teleportation and syndrome/final-result
plots. `register_names` and `register_qubits` describe the actual exported names
and logical-qubit ordering, including exporter-generated name suffixes.

`qiskit_counts`, `qiskit_result`, `qm_job_id` and `qm_job` retain the downstream
output and provenance. Results are independent snapshots: rerunning a circuit
updates its measurement handles without overwriting earlier returned results.
Probabilities are available only for finally measured qubits.

For persistence, use `result.dump(path)` and
`qm_backend.results.QMResult.load(path)`. This preserves feedback/history as well
as final samples; live job/result objects are not restored. Qibo's generic
`load_result` does not register this external subclass.

## Requirements and current limits

- Requires the CQT-qibo fork with the `eo-qm-backend` integration, commit
  `e475bc635d605f77487f1f7438faa7097ad23a3a` or a compatible descendant.
  Public `qibo==0.3.7` alone is insufficient. The server checkout was verified at
  that commit after Elis pushed/pulled it.
- The user supplies suitable placement. Unknown/duplicate names, wrong lengths,
  unsupported target operations and routing outside the selected set are rejected.
- At least one final non-feedback measurement is required. Repeated reads should
  use collapsing intermediate measurements; duplicate final qubit reads are
  unsupported. Simulator initial-state inputs, artificial measurement bit-flip
  noise and batch execution are unsupported. Shots must be a positive integer.
- Runtime setup uses `qiskit-qm-provider` directly, the extracted macro additions,
  and site-specific `quam_config`. Arthur's original Qibo provider remains
  installed as reference but is not imported by this backend.
- The environment retains the known conflict: Qibo requires `cma>=4,<5`,
  qibocal 0.2.6 requires `cma>=3.3,<4`, and cma is 3.4.0. This hardware route
  does not invoke CMA; unrelated optimization/calibration compatibility is not
  established.
- Only Elis submits Slurm jobs. Installing/importing/preparing does not submit
  jobs; calling `circuit(...)` now delegates actual execution to QM.

See [ROADMAP.md](ROADMAP.md) for deferred work and
[tests/README.md](tests/README.md) for validation details.

## Standalone fast-reset script

`EO_examples/runner.py` is an ordinary one-qubit Qibo script using
`platform="sinq20"`, physical qubit q5 and 1,000 shots. Its `#SBATCH --export`
directive supplies `QM_BACKEND_PLATFORMS`, so no separate shell export is needed
when submitting that file. Its headers select the isolated Python interpreter
and put `.out`/`.err` files in `test-qm-backend/slurm_logs/`.

```bash
sbatch /mnt/home/nqch-deploy/test-qm-backend/qm-backend/EO_examples/runner.py
```

This is a hardware execution command for the user to submit. The script has no
demo selector, command-line argument parser or simulation/offline-mode switch.

## Attribution

Adapted from the relevant parts of Arthur Strauss's
[qibo-qm-provider](https://github.com/arthurostrauss/qibo-qm-provider), Apache-2.0.
[qiskit-qm-provider](https://github.com/arthurostrauss/qiskit-qm-provider) and
`qm-qasm` remain downstream dependencies. See [NOTICE](NOTICE).
