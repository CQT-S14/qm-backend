"""Qibo discovery entry point for the dedicated Qiskit-to-QM hardware route."""

from .backend import QMBackend

__all__ = ["MetaBackend", "QMBackend"]

__version__ = "0.0.1.dev0"


class MetaBackend:
    """Load only our QM backend; no QiboLab platform backend is exposed."""

    @staticmethod
    def load(*, configuration_path, physical_qubits, cz_macro="cz_flattop", platform=None):
        if platform is not None:
            raise ValueError(
                "qm-backend has no selectable platform route; use configuration_path "
                "to select the QuAM configuration directory."
            )
        return QMBackend(
            configuration_path=configuration_path,
            physical_qubits=physical_qubits,
            cz_macro=cz_macro,
        )

    @staticmethod
    def list_available():
        """Report the implementation, not hardware availability or readiness."""
        return {"qm-backend": True}
