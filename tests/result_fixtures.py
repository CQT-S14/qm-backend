"""Real Qiskit result containers with explicit synthetic, shot-ordered memory."""

from collections import Counter

from qiskit.result import Result
from qiskit.result.models import ExperimentResult, ExperimentResultData


def qiskit_result(native, memory):
    return Result(
        results=[ExperimentResult(
            shots=len(memory), success=True,
            data=ExperimentResultData(counts=dict(Counter(memory)), memory=list(memory)),
            header={"name": native.name, "memory_slots": native.num_clbits,
                    "creg_sizes": [[reg.name, reg.size] for reg in native.cregs]},
        )], backend_name="synthetic-QM", backend_version="0", job_id="synthetic-job",
        qobj_id=None, success=True,
    )
