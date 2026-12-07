"""Long beam loss monitors (wire scan detectors), looked up by name in slac-db

Read and write values with ``lblm.get(name)`` / ``lblm.put(name, value)``:
``gain``, ``bypass``, ``gated_integral`` and ``i0_loss``, where slac-db has
them for the device.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element


class LBLM(slac_devices.element.Device):
    """LBLM

    Attributes:
        device_name (str): MAD name, e.g. ``LBLM30A``
        meta (PKDict): slac-db metadata and accessors
    """

    def scan_buffer(self, buffer, **kwargs):
        """Per-pulse FAST signal recorded in a timing buffer

        Args:
            buffer (slac_timing.Buffer): reserved buffer
            kwargs (dict): passed to ``buffer.get``
        Returns:
            numpy.ndarray: FAST values
        """
        # POSIT: slac-db has no accessor for FAST; it is only read from a buffer
        return buffer.get(self.meta.cs_name + ":FAST", **kwargs)

    def __repr__(self):
        return f"<LBLM {self.device_name}>"


class LBLMCollection(slac_devices.BaseModel):
    lblms: Dict[str, LBLM]

    @field_validator("lblms", mode="before")
    def validate_lblms(cls, v):
        return {n: d if isinstance(d, LBLM) else LBLM(n) for n, d in v.items()}
