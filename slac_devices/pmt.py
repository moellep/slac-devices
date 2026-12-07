"""Photomultiplier tubes (wire scan detectors), looked up by name in slac-db

Read the current value with ``pmt.get("qdcraw")``.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element


class PMT(slac_devices.element.Device):
    """PMT

    Attributes:
        device_name (str): MAD name, e.g. ``PMT756``
        meta (PKDict): slac-db metadata and accessors
    """

    def __init__(self, device_name):
        super().__init__(device_name)
        if not self.has_accessor("qdcraw"):
            raise slac_devices.element.DeviceError(
                f"no qdcraw accessor for device={device_name}"
            )

    def scan_buffer(self, buffer, **kwargs):
        """Per-pulse QDCRAW recorded in a timing buffer

        Args:
            buffer (slac_timing.Buffer): reserved buffer
            kwargs (dict): passed to ``buffer.get``
        Returns:
            numpy.ndarray: QDCRAW values
        """
        return buffer.get(self.meta.accessor.qdcraw.cs_address, **kwargs)

    def __repr__(self):
        return f"<PMT {self.device_name}>"


class PMTCollection(slac_devices.BaseModel):
    pmts: Dict[str, PMT]

    @field_validator("pmts", mode="before")
    def validate_pmts(cls, v):
        rv = {}
        for n, p in v.items():
            if not isinstance(p, PMT):
                try:
                    p = PMT(n)
                except slac_devices.element.DeviceError as e:
                    pkdlog("skipping pmt={} error={}", n, e)
                    continue
            rv[n] = p
        return rv
