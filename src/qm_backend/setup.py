"""Load the same external configuration and CZ selection as the working demos."""

import json
import os
from pathlib import Path


def resolve_configuration_path(*, platform=None, configuration_path=None):
    """Resolve a named QuAM configuration; this never loads a QiboLab Platform."""
    if (platform is None) == (configuration_path is None):
        raise ValueError("Supply exactly one of platform or configuration_path")
    if configuration_path is not None:
        return Path(configuration_path).expanduser().resolve()
    if not isinstance(platform, str):
        raise TypeError("platform must be a string naming a QM configuration")
    if not platform.strip() or platform in {".", ".."} or "/" in platform or "\\" in platform:
        raise ValueError("platform must be a single configuration-folder name, such as 'sinq20'")
    root = os.environ.get("QM_BACKEND_PLATFORMS")
    if root is None or not root.strip():
        raise RuntimeError(
            "QM_BACKEND_PLATFORMS is not set; set it to the parent directory of "
            "your QM configurations, or provide configuration_path instead"
        )
    path = (Path(root).expanduser() / platform).resolve()
    if not path.is_dir():
        raise FileNotFoundError(f"QM platform {platform!r} was not found at {path}")
    return path


def load_machine(configuration_path: Path):
    """Load fresh in-memory QuAM state; never save changes to configuration files."""
    state_path = configuration_path / "state.json"
    wiring_path = configuration_path / "wiring.json"
    for path in (state_path, wiring_path):
        if not path.is_file():
            raise FileNotFoundError(f"Required QM configuration file is missing: {path}")
    with wiring_path.open() as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("wiring.json must contain a JSON object")
    for key in ("wiring", "network"):
        if not isinstance(payload.get(key), dict):
            raise ValueError(f"wiring.json must contain a '{key}' object")

    from quam_config import Quam

    machine = Quam.load(filepath_or_dict=state_path)
    machine.wiring = payload["wiring"]
    machine.network = payload["network"]
    return machine


def create_qiskit_backend(machine, *, cz_macro):
    """Construct and populate the target; do not access qmm/qm or run methods."""
    # Validate all pair aliases before constructing a backend or modifying macros.
    for name, pair in machine.qubit_pairs.items():
        if cz_macro not in pair.macros or pair.macros[cz_macro] is None:
            raise ValueError(f"QuAM qubit pair {name!r} has no usable {cz_macro!r} macro")

    from qiskit_qm_provider.backend.flux_tunable_transmon_backend import (
        FluxTunableTransmonBackend,
    )

    from .macros import install_macros

    backend = FluxTunableTransmonBackend(machine)
    for pair in machine.qubit_pairs.values():
        pair.macros["cz"] = pair.macros[cz_macro]
    install_macros(backend)
    return backend
