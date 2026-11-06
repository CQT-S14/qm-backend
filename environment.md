# First-time setup of the conditional-operation QM environment

These instructions reconstruct **the original process used to create the
`test_qm_run` environment on 20 October 2026**, followed by the compiler update
used for the later Switch demonstrations. 

The original setup did **not** rebuild all packages from Paul's private source
repositories. We created an empty Python 3.12 environment, copied a selected
dependency set from **Paul's installed environment**, and then installed our
Qibo fork editable. Seven package versions were unavailable from the configured
package index (ie. private Paul user installed, so not available to user nqch-deploy), so we used some workarounds to overcome this.

All commands below run on the NQCH login server. They document the process of creating the environment needed to run conditional operations in the hardware.

## 1. Identify the actual package source

Connect:

```bash
ssh cqt-paul-server-nqch-deploy
```

| Item | Absolute path |
| --- | --- |
| **Paul's installed environment: original package source** | `/mnt/scratch/envs/qibo-qm-temp` |
| Interpreter for reading Paul's installed package metadata | `/mnt/scratch/envs/qibo-qm-temp/bin/python` |
| Installed package files copied from Paul | `/mnt/scratch/envs/qibo-qm-temp/lib/python3.12/site-packages` |
| System Python used to create our empty environment | `/usr/local/bin/python3.12` |
| Original destination created for test_qm_run | `/mnt/scratch/nqch-deploy/eo-switch-native-execution-venv` |
| Original editable Qibo checkout | `/mnt/home/nqch-deploy/test_qm_run/CQT-qibo` |
| New backend development destination | `/mnt/home/nqch-deploy/test-qm-backend/.venv` |
| New backend's separate Qibo checkout | `/mnt/home/nqch-deploy/test-qm-backend/CQT-qibo` |

Read access to Paul's installed environment is required for this first-time
recipe. That location was readable by `nqch-deploy` during the original setup
and was checked again on 6 November. Another account may need access granted.
Paul's environment is read only throughout this procedure.

### Packages that could not be obtained at their installed versions from the index

All seven were obtained from the installed package files under Paul's
`site-packages` above, together with their metadata and dependencies.

| Distribution | Version | Installed content to locate inside that site-packages directory |
| --- | --- | --- |
| qibo-qm-provider | 0.1.0 | `qibo_qm_provider/`, `qibo_qm_provider-0.1.0.dist-info/` |
| superconducting-calibrations | 0.1.0 | Includes `quam_config/`; full file list in `superconducting_calibrations-0.1.0.dist-info/RECORD` |
| qdac-2-driver-py | 0.5.0 | Full file list in `qdac_2_driver_py-0.5.0.dist-info/RECORD` |
| qibo-quam | 0.0.0 | Full file list in `qibo_quam-0.0.0.dist-info/RECORD` |
| quam-builder | 0.6.0 | Full file list in `quam_builder-0.6.0.dist-info/RECORD` |
| quam-state-manager | 0.9.8 | Full file list in `quam_state_manager-0.9.8.dist-info/RECORD` |
| qualibration-libs | 0.3.1 | Full file list in `qualibration_libs-0.3.1.dist-info/RECORD` |

For example, the complete list of installed files supplying `quam_config`
is recorded at:

```text
/mnt/scratch/envs/qibo-qm-temp/lib/python3.12/site-packages/superconducting_calibrations-0.1.0.dist-info/RECORD
```

Do not copy only those seven module folders: the dependency set and
`.dist-info` metadata are also required. Step 4 handles the full selection.

The original private source folders were listed in installation provenance,
including:

- `/mnt/home/nqch_paul/Documents/qm-20q-test/qibo-qm-provider`
- `/mnt/home/nqch_paul/Documents/qm-20q-test/customer-cqt-rainer-lab/20Q/superconducting`
- `/mnt/home/nqch_paul/Documents/qm-20q-test/customer-cqt-rainer-lab/20Q/superconducting/quam_config/qdac2-driver`
- `/mnt/home/nqch_paul/Documents/qm-20q-test/qiboquam`

**Those folders were not used as installation inputs in our original setup.**
Neither access to them nor building inside them is required by this recipe.

## 2. Choose new destination paths and create an empty environment

The historical environment and the current backend environment already exist.
For a fresh recreation, choose unused paths. The example uses a separate folder
owned by `nqch-deploy`; change the three destination variables as needed.

```bash
export QM_SOURCE=/mnt/scratch/envs/qibo-qm-temp
export QM_WORK=/mnt/home/nqch-deploy/qm-environment-recreation
export QM_ENV="$QM_WORK/.venv"
export QM_QIBO="$QM_WORK/CQT-qibo"

test ! -e "$QM_WORK" || { echo "Choose an unused workspace"; exit 1; }
test -x "$QM_SOURCE/bin/python" || exit 1
/usr/local/bin/python3.12 --version
"$QM_SOURCE/bin/python" -B --version
mkdir -p "$QM_WORK"
/usr/local/bin/python3.12 -m venv "$QM_ENV"
cat "$QM_ENV/pyvenv.cfg"
```

The original system Python was **3.12.10**. Use the same Python minor version and
server architecture because the source includes compiled extensions.
`include-system-site-packages` must be `false`.

Historically, we first proposed a destination under `/mnt/scratch/envs`, found
that `nqch-deploy` could not write there, and obtained approval to use its own
scratch directory. That is the recovered reason for the original destination
`/mnt/scratch/nqch-deploy/eo-switch-native-execution-venv`; it was not a Python
requirement to place environments on scratch.

## 3. Record and inspect Paul's package versions

Use Paul's interpreter only for reading its packages. Disable bytecode creation
so these reads do not write cache files into his installation.

```bash
"$QM_SOURCE/bin/python" -B -m pip list --format=freeze \
  > "$QM_WORK/paul-all-package-versions.txt"

"$QM_SOURCE/bin/python" -B -m pip check
```

At the original setup, Paul's environment had 226 distributions. Important
versions were:

| Package | Original version in Paul’s environment |
| --- | --- |
| qibo | 0.3.3; replaced by our fork later |
| qibo-qm-provider | 0.1.0 |
| qiskit-qm-provider | 0.3.5 |
| qiskit | 1.4.6 |
| qiskit-qasm3-import | 0.6.0 |
| qm-qasm | **1.7.7**; updated later |
| qm-qua | 1.3.1 |
| quam / quam-builder | 0.6.0 / 0.6.0 |
| qibolab / qibocal | 0.2.17 / 0.2.6 |
| cma | 3.4.0 |

The original pre-editable-install version manifest was saved at:

```text
/mnt/scratch/nqch-deploy/eo-switch-native-execution-venv/paul-qm-package-versions.txt
```

A copy is included here as
[`environment/original-test-qm-run-versions.txt`](environment/original-test-qm-run-versions.txt).
It lists 215 copied distributions plus the new environment's pip. It is a
historical snapshot: its Qibo and compiler versions precede the changes below.

If Paul's current environment differs, review those differences before claiming
to have recreated the historical stack. Package versions do not capture later
unrecorded source edits; the historical installed payloads were not archived
as immutable wheels during the first setup.

## 4. Populate the empty environment from Paul's installed package files

The original selection started from these four packages and followed their
installed requirements:

```text
qibo
qibo-qm-provider
superconducting-calibrations
qibo-quam
```

We deliberately left out `qibojit`: it was unnecessary for this hardware route
and Paul's environment reported dependency conflicts involving it.
The original traversal evaluated markers with an empty extra; it did not add
all optional extras such as pandas HTML parsers.

The following is a reusable rendering of the original metadata-traversal and
file-copy operation, with destination paths supplied by the variables above.
Run it using **Paul's Python** so distribution lookup reads HIS package metadata:

```bash
"$QM_SOURCE/bin/python" -B - <<'PY'
import importlib.metadata as metadata
import os
from pathlib import Path
import shutil
import sys

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

source_env = Path(os.environ["QM_SOURCE"]).resolve()
destination_env = Path(os.environ["QM_ENV"]).resolve()
assert Path(sys.prefix).resolve() == source_env
assert destination_env != source_env
assert (destination_env / "pyvenv.cfg").is_file()

source_base = source_env / "lib/python3.12/site-packages"
destination_base = destination_env / "lib/python3.12/site-packages"
pending = ["qibo", "qibo-qm-provider", "superconducting-calibrations", "qibo-quam"]
selected = set()
while pending:
    name = canonicalize_name(pending.pop())
    if name in selected:
        continue
    distribution = metadata.distribution(name)
    selected.add(name)
    for text in distribution.requires or []:
        requirement = Requirement(text)
        if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
            pending.append(requirement.name)

# Collect and validate every file before copying any package payload.
files = {}
skipped_outside_site = set()
for name in sorted(selected):
    distribution = metadata.distribution(name)
    if not distribution.files:
        raise RuntimeError(f"No installed file inventory for {name}")
    for entry in distribution.files:
        source = Path(distribution.locate_file(entry)).resolve(strict=True)
        if not source.is_relative_to(source_base):
            skipped_outside_site.add(str(source))
            continue
        if source.suffix == ".pyc" or not source.is_file():
            continue
        relative = source.relative_to(source_base)
        target = destination_base / relative
        if target.exists():
            raise RuntimeError(f"Destination file already exists: {target}")
        files[str(relative)] = source

print(f"Selected {len(selected)} distributions; {len(files)} package files")
for relative, source in sorted(files.items()):
    target = destination_base / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)

(destination_env / "paul-qm-package-versions.txt").write_text(
    "".join(
        f"{metadata.distribution(name).metadata['Name']}=={metadata.distribution(name).version}\n"
        for name in sorted(selected)
    )
)
(destination_env / "not-copied-outside-site-packages.txt").write_text(
    "\n".join(sorted(skipped_outside_site)) + "\n"
)
print("Package copy complete")
PY
```

Stop if this fails. The historical run copied **215 distributions / 55,499
package files**. An equivalent selection against an unchanged source should
match that inventory; different counts need investigation.

This operation copies independent files; it does not activate Paul's environment,
share its `site-packages`, or build anything in his private folders.
Its metadata retains original installation provenance, but that provenance is
not an editable runtime link to those source directories.

**Original limitation:** console scripts and Jupyter assets outside
`site-packages` were not copied. Python imports and `python -m pip` were checked;
this first-time method does not recreate every command-line launcher in Paul's
environment.

## 5. Check the copied stack before replacing Qibo

```bash
"$QM_ENV/bin/python" -B -m pip list --format=freeze \
  > "$QM_WORK/copied-package-versions.txt"
"$QM_ENV/bin/python" -B -m pip check

"$QM_ENV/bin/python" -B - <<'PY'
from qibo_qm_provider import FluxTunableTransmonBackend, add_basic_macros
from quam_config import Quam
from qibo import Circuit, gates
import qiskit.qasm3
print("QM and QASM imports OK")
PY
```

At this stage in the historical run, Qibo was still **0.3.3**,
`pip check` reported no broken requirements, and these imports passed.
No backend instance, machine connection or hardware job is created by this
import check.

## 6. Obtain our Qibo fork and install it editable

In the original setup, Elis had already cloned the repository in
`/mnt/home/nqch-deploy/test_qm_run/CQT-qibo`. For a new workspace:

```bash
git clone --branch eo-switch-native-execution \
  https://github.com/CQT-S14/CQT-qibo.git "$QM_QIBO"
git -C "$QM_QIBO" checkout --detach 65779943a105c10311888bf42bbc8128d2015d8f
git -C "$QM_QIBO" status --short
```

This requires access to the CQT-S14 repository. If using an existing approved
checkout instead, set `QM_QIBO` to its absolute path and verify the commit.
A public `qibo==0.3.7` installation is not a replacement for this fork.

Install with the **new environment's interpreter**:

```bash
mkdir -p "$QM_ENV/.tmp"
TMPDIR="$QM_ENV/.tmp" PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
  "$QM_ENV/bin/python" -m pip install --no-deps --editable "$QM_QIBO"
```

This is the original installation approach: pip uses temporary build isolation
and obtains the build requirements declared by Qibo's `pyproject.toml`.
Those build requirements must be obtainable from the configured index.
We did not separately install `uv_build` into the runtime environment during
that first setup; that was a choice made during the later backend setup.

The editable install replaces copied Qibo 0.3.3 with our Qibo **0.3.7** and leaves
the rest of the stack unchanged because of `--no-deps`.

Check it:

```bash
"$QM_ENV/bin/python" -B -c 'import qibo; print(qibo.__version__); print(qibo.__file__)'
"$QM_ENV/bin/python" -B -m pip check
git -C "$QM_QIBO" status --short
```

Qibo must import from `$QM_QIBO/src/qibo`; the Git checkout should remain clean.
After this replacement, the expected dependency failure is:

```text
qibo 0.3.7 has requirement cma<5.0.0,>=4.0.0, but you have cma 3.4.0.
```

qibocal 0.2.6 requires CMA 3, while the fork requires CMA 4. We retained CMA 3.4.0
to preserve the QM stack. The demonstrated circuit-to-hardware route does not
invoke CMA; this does not establish compatibility for other Qibo/qibocal uses.

## 7. Apply the subsequent compiler update for the working Switch demonstrations

The first environment initially had `qm-qasm 1.7.7`. Simple IfElse worked, but
the tested register comparisons used by Switch were compiled incorrectly.
The later recorded change was:

```bash
"$QM_ENV/bin/python" -m pip install --upgrade --no-deps qm-qasm==1.8.0
"$QM_ENV/bin/python" -B -c 'import importlib.metadata as m; print(m.version("qm-qasm"))'
```

The upgrade command is recovered from the 21 October session. It changes the
compiler only in the new environment. The later saved Switch demonstrations
used the updated stack; do not stop at the original 1.7.7 if recreating that
later working setup.

## 8. Verify isolation and record the resulting versions

```bash
"$QM_ENV/bin/python" -B - <<'PY'
import os
from pathlib import Path
import sys
import qibo
import qiskit
import qibo_qm_provider
import quam_config

destination = Path(os.environ["QM_ENV"]).resolve()
source = Path(os.environ["QM_SOURCE"]).resolve()
checkout = Path(os.environ["QM_QIBO"]).resolve()

assert Path(sys.prefix).resolve() == destination
assert sys.prefix != sys.base_prefix
assert Path(qibo.__file__).resolve().is_relative_to(checkout)
for module in (qiskit, qibo_qm_provider, quam_config):
    assert Path(module.__file__).resolve().is_relative_to(destination), module.__file__
for path in sys.path:
    assert not path.startswith(str(source) + "/"), path
site = destination / "lib/python3.12/site-packages"
assert not any(p.is_symlink() for p in site.rglob("*"))
print("Independent package installation and editable Qibo paths verified")
PY

"$QM_ENV/bin/python" -B -m pip list --format=freeze \
  > "$QM_WORK/final-package-versions.txt"
"$QM_ENV/bin/python" -B -m pip check
```

The final `pip check` still reports the known CMA mismatch. Any additional
failure needs investigation. The missing pandas HTML extras are a consequence
of the original selection method; they are not required for the demonstrated
circuit export/compilation route, and ordinary `pip check` does not validate
requested extras.

Setup is now complete for the original conditional-operation hardware stack.
Loading external sinq20 state/wiring and executing circuits are separate steps.
Only Elis submits Slurm jobs; none are submitted by this recipe.

## Applying this to qm-backend development

The actual backend environment is
`/mnt/home/nqch-deploy/test-qm-backend/.venv`, with its own Qibo checkout and
backend source under `/mnt/home/nqch-deploy/test-qm-backend`.

On 6 November, we populated that second environment using independent wheels
reconstructed from the completed `test_qm_run` stack, then installed its
separate Qibo checkout and backend skeleton editable. That later shortcut is
recorded in [the baseline](environment/BASELINE.md) and
[the installation record](environment/installation-record.json); it is not the
first-time recipe above.

After preparing a fresh stack using steps 1–8, a backend developer also needs
the `qm-backend` source tree and an editable installation of it:

```bash
"$QM_ENV/bin/python" -m pip install --no-deps --editable /absolute/path/to/qm-backend
```

Its own declared build requirements must be obtainable. This adds the backend
package to the environment; it does not implement any of the pending runtime
features. Future work is tracked in [ROADMAP.md](ROADMAP.md).

## Evidence and limits of this reconstruction

The original environment-creation command, dependency traversal/copy operation,
editable-install command and their successful outputs were recovered from the
20 October session. The compiler upgrade command was recovered from the
21 October session. The original version manifest and Paul's source environment
were read again on 6 November.

The inline copy script above adapts the original operation to explicit
destination variables and validates collisions before copying. It has been
syntax-checked, not executed to create another environment during this
documentation correction. Neither existing environment nor Paul's source was
modified.
