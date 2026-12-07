"""Transverse deflecting cavities, looked up by name in slac-db

Read and write values with ``tcav.get(name)`` / ``tcav.put(name, value)``
using slac-db's accessor names (e.g. ``amplitude_des_beamcode1``,
``phase_fbenb``); an enum's choices are ``tcav.accessor(name).choices``.
``meta.l_eff`` (m) and ``meta.rf_freq`` (MHz) come from slac-db.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element


class TCAV(slac_devices.element.Device):
    """TCAV

    Attributes:
        device_name (str): MAD name, e.g. ``TCAV0``
        meta (PKDict): slac-db metadata and accessors
    """

    def __repr__(self):
        return f"<TCAV {self.device_name}>"


class TCAVCollection(slac_devices.BaseModel):
    tcavs: Dict[str, TCAV]

    @field_validator("tcavs", mode="before")
    def validate_tcavs(cls, v):
        return {n: t if isinstance(t, TCAV) else TCAV(n) for n, t in v.items()}
