# Copyright 2026 Arthur Strauss
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Macro additions adapted from Arthur Strauss's qibo-qm-provider.

Modified for qm-backend: accept only our downstream Qiskit QM backend, omit
Qibo-provider unwrapping and imports, and shorten documentation. Keep the same
GPI2/Z definitions and downstream standard-macro installation as the demos.
"""

import numpy as np
from quam.components.macro import QubitMacro
from quam.core import quam_dataclass


@quam_dataclass
class GPI2Macro(QubitMacro):
    """Equatorial pi/2 rotation via existing rz and sx macros."""

    sx_macro: str = "sx"
    rz_macro: str = "rz"

    def apply(self, phi, **kwargs):
        macros = self.qubit.macros
        rz, sx = macros[self.rz_macro], macros[self.sx_macro]
        rz.apply(-phi)
        sx.apply()
        rz.apply(phi)

    @property
    def inferred_duration(self):
        macros = self.qubit.macros
        durations = [macros[name].duration for name in (self.rz_macro, self.sx_macro, self.rz_macro)]
        if any(duration is None for duration in durations):
            return None
        return sum(durations)


@quam_dataclass
class ZMacro(QubitMacro):
    """Z via the existing rz macro, up to global phase."""

    rz_macro: str = "rz"

    def apply(self, **kwargs):
        self.qubit.macros[self.rz_macro].apply(np.pi)

    @property
    def inferred_duration(self):
        return self.qubit.macros[self.rz_macro].duration


def install_macros(backend):
    """Install standard macros plus the same GPI2/Z additions as the demo setup."""
    from qiskit_qm_provider.quam_macros.superconducting.add_basic_macros import (
        add_basic_macros,
    )

    machine = backend.machine
    add_basic_macros(machine)
    for qubit in machine.active_qubits:
        if "gpi2" not in qubit.macros and {"sx", "rz"} <= set(qubit.macros):
            qubit.macros["gpi2"] = GPI2Macro()
        if "z" not in qubit.macros and "rz" in qubit.macros:
            qubit.macros["z"] = ZMacro()
    backend.update_target()
