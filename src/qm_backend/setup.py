"""Load the same external configuration and CZ selection as the working demos."""

import json
from pathlib import Path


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
