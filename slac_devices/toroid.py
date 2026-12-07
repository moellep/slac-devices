"""Toroids (current monitors), looked up by name in slac-db

Read the current charge with ``toroid.get("tmit")``.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element


class Toroid(slac_devices.element.Device):
    """Toroid

    Attributes:
        device_name (str): MAD name, e.g. ``IM02``
        meta (PKDict): slac-db metadata and accessors
    """

    def tmit_buffer(self, buffer, **kwargs):
        """Per-pulse TMIT recorded in a timing buffer

        Args:
            buffer (slac_timing.Buffer): reserved buffer
            kwargs (dict): passed to ``buffer.get``
        Returns:
            numpy.ndarray: TMIT values
        """
        # buffer is a slac_timing.Buffer
        return buffer.get(self.meta.cs_name + ":TMIT", **kwargs)

    def __repr__(self):
        return f"<Toroid {self.device_name}>"


class ToroidCollection(slac_devices.BaseModel):
    toroids: Dict[str, Toroid]

    @field_validator("toroids", mode="before")
    def validate_toroids(cls, v):
        return {n: t if isinstance(t, Toroid) else Toroid(n) for n, t in v.items()}
