"""Wire scanners, looked up by name in slac-db

Read and write a wire's values with its accessors, e.g.
``wire.get("motor_rbv")`` or ``wire.put("speed", v)``; `Wire` adds methods for
operations with logic of their own. Metadata (``area``, ``detectors``,
``jitter_bpms``, ...) is ``wire.meta``.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from enum import Enum
from pydantic import (
    BaseModel,
    Field,
    field_validator,
)
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element

_PROFILES = ("x", "y", "u")


class SpeedState(str, Enum):
    """Validity of a profile's scan speed."""

    OK = "ok"  # speed_floor < speed < speed_max
    TOO_FAST = "too_fast"  # speed >= speed_max: range too wide
    TOO_SLOW = "too_slow"  # speed <= speed_floor: range too narrow
    NO_BEAM = "no_beam"  # beam rate is 0, speed is meaningless
    BAD_RANGE = "bad_range"  # inner >= outer


class RangeStatus(BaseModel):
    """Result of checking one profile's scan range against the speed limits.

    ``state`` is decided in order: BAD_RANGE, NO_BEAM, TOO_FAST, TOO_SLOW,
    then OK. Both speed limits are exclusive.

    Speed scales linearly with range width, so ``min_width`` and
    ``max_width`` give the range widths at which the speed would reach
    each limit.
    """

    profile: str = Field(description="Profile checked: x, y or u")
    state: SpeedState = Field(description="Result of the speed check")
    speed: float = Field(description="IOC-calculated scan speed (um/s)")
    speed_floor: float = Field(description="Minimum allowed speed (um/s)")
    speed_max: float = Field(description="Maximum allowed speed (um/s)")
    inner: float = Field(description="Inner range endpoint (um)")
    outer: float = Field(description="Outer range endpoint (um)")
    scan_pulses: int = Field(description="Beam pulses per scan")
    beam_rate: float = Field(description="Beam rate (Hz)")

    @classmethod
    def from_values(cls, **kwargs):
        """Decide the state from the profile's values

        Args:
            kwargs (dict): every field except ``state``
        Returns:
            RangeStatus: with ``state`` set
        """
        # Accessor values may be numpy scalars
        k = {n: v if n == "profile" else float(v) for n, v in kwargs.items()}
        k["scan_pulses"] = int(k["scan_pulses"])
        if k["inner"] >= k["outer"]:
            s = SpeedState.BAD_RANGE
        elif not k["beam_rate"]:
            s = SpeedState.NO_BEAM
        elif k["speed"] >= k["speed_max"]:
            s = SpeedState.TOO_FAST
        elif k["speed"] <= k["speed_floor"]:
            s = SpeedState.TOO_SLOW
        else:
            s = SpeedState.OK
        return cls(state=s, **k)

    @property
    def valid(self) -> bool:
        return self.state == SpeedState.OK

    @property
    def width(self) -> float:
        """Range width (um)."""
        return self.outer - self.inner

    @property
    def min_width(self) -> float:
        """Range width (um) at which the speed reaches speed_floor."""
        return self.width * self.speed_floor / self.speed

    @property
    def max_width(self) -> float:
        """Range width (um) at which the speed reaches speed_max."""
        return self.width * self.speed_max / self.speed


class Wire(slac_devices.element.Device):
    """Wire scanner

    Attributes:
        device_name (str): MAD name, e.g. ``WS28144``
        meta (PKDict): slac-db metadata and accessors
    """

    def abort_scan(self):
        """Abort the active scan"""
        self.put("abort_scan", 1)

    def get_active_profiles(self):
        """Profiles that the next scan will scan

        Returns:
            list: of ``x``, ``y`` and ``u``, in that order
        """
        return [p for p in _PROFILES if self.get(f"use_{p}_wire")]

    def get_invalid_profiles(self):
        """Active profiles whose scan range gives an invalid speed

        Returns:
            list: `RangeStatus` of each invalid active profile
        """
        return [
            s
            for s in (self.get_range_status(p) for p in self.get_active_profiles())
            if not s.valid
        ]

    def get_mps_speed_um(self):
        """MPS (Machine Protection System) speed limit

        Returns:
            float: um/s (the PV is in mm/s)
        """
        return self.get("mps_speed") * 1000

    def get_range(self, profile):
        """Scan range of a profile

        Args:
            profile (str): x, y or u
        Returns:
            list: [inner, outer] in um
        """
        p = _profile(profile)
        return [self.get(f"{p}_wire_inner"), self.get(f"{p}_wire_outer")]

    def get_range_status(self, profile):
        """Check whether a profile's scan range gives a valid wire speed

        The IOC calculates each profile's scan speed (``{x,y,u}_speed_calc``)
        from the range, beam rate and scan pulses. The speed is valid when
        ``get_speed_floor_um() < speed < speed_max``.

        Args:
            profile (str): x, y or u
        Returns:
            RangeStatus: the speed state and the values it was decided from
        """
        p = _profile(profile)
        i, o = self.get_range(p)
        return RangeStatus.from_values(
            profile=p,
            speed=self.get(f"{p}_speed_calc"),
            speed_floor=self.get_speed_floor_um(),
            speed_max=self.get("speed_max"),
            inner=i,
            outer=o,
            scan_pulses=self.get("scan_pulses"),
            beam_rate=self.get("beam_rate"),
        )

    def get_speed_floor_um(self):
        """Lowest allowed scan speed: the higher of ``speed_min`` and the MPS limit

        Returns:
            float: um/s
        """
        return max(self.get("speed_min"), self.get_mps_speed_um())

    def initialize(self):
        """Initialize the motor"""
        self.put("initialize", 1)

    def position_buffer(self, buffer, **kwargs):
        """Wire positions recorded in a timing buffer

        Args:
            buffer (slac_timing.Buffer): reserved buffer
            kwargs (dict): passed to ``buffer.get``
        Returns:
            numpy.ndarray: positions
        """
        # buffer is a slac_timing.Buffer
        return buffer.get(self.meta.cs_name + ":POSN", **kwargs)

    def retract(self):
        """Retract the wire"""
        self.put("retract", 1)

    def set_range(self, profile, inner, outer):
        """Set a profile's scan range

        Args:
            profile (str): x, y or u
            inner (int): um, less than outer
            outer (int): um
        """
        p = _profile(profile)
        if inner >= outer:
            raise ValueError(f"inner={inner} must be less than outer={outer}")
        self.put(f"{p}_wire_inner", inner)
        self.put(f"{p}_wire_outer", outer)

    def set_use(self, profile, value):
        """Choose whether the next scan scans a profile

        Args:
            profile (str): x, y or u
            value (bool): True to scan it
        """
        if not isinstance(value, bool):
            raise ValueError(f"value={value} must be a bool")
        self.put(f"use_{_profile(profile)}_wire", value)

    def start_scan(self):
        """Start a scan with the current parameters"""
        self.put("start_scan", 1)

    def __repr__(self):
        return f"<Wire {self.device_name}>"


class WireCollection(slac_devices.BaseModel):
    wires: Dict[str, Wire]

    @field_validator("wires", mode="before")
    def validate_wires(cls, v):
        return {n: w if isinstance(w, Wire) else Wire(n) for n, w in v.items()}


def _profile(value):
    v = value.lower() if isinstance(value, str) else None
    if v not in _PROFILES:
        raise ValueError(f"profile={value} must be x, y or u")
    return v
