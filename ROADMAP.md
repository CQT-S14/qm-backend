# Roadmap

## Agreed prototype scope

Reproduce the current CQT conditional-operation hardware demonstrations through
a selectable Qibo backend, with user-supplied physical placement and the existing
two Qiskit transpilation passes. Exclude the QiboLab platform/pulse path.

## Implemented through step 7; step 8 offline checks and commands prepared

- Project skeleton and separate server environment.
- Machine/configuration loading and the working macro setup, using the
  downstream Qiskit QM backend directly.
- Exclusive `qibo.set_backend("qm-backend", ...)` loader with explicit
  configuration selection and physical names in logical-wire order.
- Named `platform="sinq20"` lookup through `QM_BACKEND_PLATFORMS`, implemented
  in `setup.py` without constructing a QiboLab Platform. An explicit
  `configuration_path` remains an alternative; the two inputs are mutually
  exclusive. The standalone runner supplies the lookup setting via Slurm export.
- Offline tests for selection, configuration, invalid inputs and real sinq20
  setup with network connections blocked.
- `prepare_circuit`: QASM 3 conversion, explicit placement, the two established
  Qiskit transpilation calls, input/structure/target checks and optional QUA
  preflight. All four existing demo circuits compile offline, including Switch.
  No hardware execution has been performed through this backend.
- Local CQT-qibo circuit-level capability flags admit conditional circuits and
  bypass global transpilation for this backend. `circuit(...)` reaches the
  existing preparation pipeline and then the downstream QM execution stage.
  Native simulator gate evaluation remains restricted to the existing backends.
- Elis committed/pushed the Qibo changes on `eo-qm-backend`; the server checkout
  was verified at `e475bc635d605f77487f1f7438faa7097ad23a3a`. Qibo changes continue
  to originate locally; no direct server Qibo edits by the assistant.
- The locally developed qm-backend code is transferred to the server under
  Elis's temporary exception to the Git deployment workflow for this repo only.
- Single-circuit execution delegates `run(..., memory=True)` to the Qiskit QM
  backend. `QMResult` preserves Qibo final measurements plus every feedback
  register and their shot-aligned correlations, raw output and job provenance.
- Repeated execution preserves earlier results and existing connection handles.
  Result persistence uses `QMResult.load`, retaining complete measurement history.

## Step 8: offline checks completed; awaiting user submission and joint review

- All four standalone demo builders export the same QASM as their original
  scripts. The runner verifies physical placement, native gates/CZ connections,
  feedback structures/registers and offline QUA compilation.
- The runner defaults to network-blocked offline mode. Hardware execution needs
  explicit `--execute` plus a user-submitted Slurm job. Every run saves artifacts
  and, on successful execution, complete results and plot-ready counts/metrics.
- Submission commands with the original 1,000/10,000-shot counts are in `examples/SLURM.md` and the server
  workspace's `SUBMIT_DEMOS.md`. No submission command was executed by the assistant.

1. Elis submits the reset check first, then reviews the returned logs/results
   with the assistant before progressing through the other demonstrations.
   Offline QUA compilation and mocked execution do not establish new hardware
   correctness or fidelity for this backend.

## Deferred milestones

- Automatic placement on suitable physical qubits.
- Broader routing, including consistent qubit mappings across conditional branches.
- Dependency slimming after required source is extracted and import paths verified.
- Reconsidering the Qiskit intermediary is a separate future investigation.
- Batch execution, feedback-only circuits, repeated final reads and extending
  Qibo's generic result loader to external result classes.

The assistant never submits Slurm jobs. Each next implementation step requires
Elis's authorization.
