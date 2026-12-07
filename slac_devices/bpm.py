"""Beam position monitors, looked up by name in slac-db

Read the current values with ``bpm.get("x")``, ``get("y")`` and
``get("tmit")``.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element


class BPM(slac_devices.element.Device):
    """BPM

    Attributes:
        device_name (str): MAD name, e.g. ``BPMDG001``
        meta (PKDict): slac-db metadata and accessors
    """

    REQUIRED_ACCESSORS = ("tmit", "x", "y")

    def buffer_data(self, buffer, accessor_name, **kwargs):
        """Per-pulse values of one accessor recorded in a timing buffer

        Args:
            buffer (slac_timing.Buffer): reserved buffer
            accessor_name (str): ``tmit``, ``x`` or ``y``
            kwargs (dict): passed to ``buffer.get``
        Returns:
            numpy.ndarray: values
        """
        return buffer.get(self.meta.accessor[accessor_name].cs_address, **kwargs)

    def scan_buffer(self, buffer, **kwargs):
        """Per-pulse X and Y recorded in a timing buffer

        Args:
            buffer (slac_timing.Buffer): reserved buffer
            kwargs (dict): passed to ``buffer.get``
        Returns:
            dict: ``x`` and ``y`` values
        """
        return {a: self.buffer_data(buffer, a, **kwargs) for a in ("x", "y")}

    def __repr__(self):
        return f"<BPM {self.device_name}>"


class BPMCollection(slac_devices.BaseModel):
    bpms: Dict[str, BPM]

    @field_validator("bpms", mode="before")
    def validate_bpms(cls, v):
        rv = {}
        for n, b in v.items():
            if not isinstance(b, BPM):
                try:
                    b = BPM(n)
                except slac_devices.element.DeviceError as e:
                    pkdlog("skipping bpm={} error={}", n, e)
                    continue
            rv[n] = b
        return rv
