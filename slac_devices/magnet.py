"""Magnets (quadrupoles, correctors, bends, solenoids), looked up by name in slac-db

Read and write plain values with ``magnet.get(name)`` /
``magnet.put(name, value)``, e.g. ``get("bact")``, ``put("bdes", 1.0)``.
Issue a ``ctrl`` command (``TRIM``, ``PERTURB``, ``DEGAUSS``, ...) with
``magnet.command(name)``; the commands are ``magnet.accessor("ctrl").choices``.
``meta.l_eff`` (m) comes from slac-db.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import slac_devices
import slac_devices.element
import time

#: |BDES - BACT| (kG or kG-m) below which a magnet is settled
_B_TOLERANCE = 0.001

#: ``ctrl`` commands that need the magnet to be ``Ready`` first
_NEED_READY = frozenset(("CALIB", "DAC_ZERO", "PERTURB", "STDZ", "TRIM"))

#: ``ctrl`` choice when the magnet is idle
_READY = "Ready"

#: seconds between BACT reads while waiting to settle
_SETTLE_POLL = 0.1

#: seconds to wait for BACT to reach BDES
_SETTLE_TIMEOUT = 5


class MagnetError(RuntimeError):
    """Magnet can't do what was asked, e.g. not ``Ready`` for a command"""

    pass


class MagnetTimeoutError(MagnetError):
    """Magnet didn't settle within the allowed time"""

    pass


class Magnet(slac_devices.element.Device):
    """Magnet

    Attributes:
        device_name (str): MAD name, e.g. ``QE03``
        meta (PKDict): slac-db metadata and accessors
    """

    REQUIRED_ACCESSORS = ("bact", "bdes", "ctrl")

    def command(self, name):
        """Issue a ``ctrl`` command, e.g. ``TRIM``

        Args:
            name (str): one of ``accessor("ctrl").choices``
        Raises:
            ValueError: the magnet has no such command
            MagnetError: ``name`` needs the magnet to be ``Ready`` and it isn't
        """
        c = self.accessor("ctrl").choices
        if name not in c:
            raise ValueError(f"command={name} not in ctrl choices={c} {self}")
        if name in _NEED_READY:
            self._assert_ready(f"command={name}")
        self.put("ctrl", c.index(name))

    def scan(self, scan_settings, function=None):
        """Set BDES to each value, wait to settle, then call ``function``

        Args:
            scan_settings (Iterable[float]): BDES values
            function (callable): called with no arguments after each setting [None]
        Raises:
            see `set_bdes`
        """
        for s in scan_settings:
            self.set_bdes(s)
            if function:
                function()

    def set_bctrl(self, value):
        """Set BCTRL, if the magnet is ``Ready``

        Args:
            value (float): BCTRL (kG or kG-m)
        Raises:
            MagnetError: magnet isn't ``Ready``
        """
        self._assert_ready("set_bctrl")
        self.put("bctrl", value)

    def set_bdes(self, value, b_tolerance=_B_TOLERANCE, settle_timeout=_SETTLE_TIMEOUT):
        """Set BDES, TRIM, and wait for BACT to reach it

        Args:
            value (float): BDES (kG or kG-m)
            b_tolerance (float): settled when |value - BACT| is less [0.001]
            settle_timeout (float): seconds to wait [5]
        Raises:
            MagnetTimeoutError: BACT didn't settle in time
            see `command`
        """
        self.put("bdes", value)
        # POSIT: Channel Access delivers puts to one IOC in order, so TRIM
        # sees the new BDES even though put doesn't wait
        self.command("TRIM")
        t = time.monotonic() + settle_timeout
        # compare with value: a read of BDES may not have the put yet
        while abs(value - self.get("bact")) >= b_tolerance:
            if time.monotonic() > t:
                raise MagnetTimeoutError(
                    f"BACT={self.get('bact')} not within {b_tolerance} of"
                    + f" BDES={value} after {settle_timeout}s {self}"
                )
            time.sleep(_SETTLE_POLL)

    def __repr__(self):
        return f"<Magnet {self.device_name}>"

    def _assert_ready(self, action):
        if (s := self.get_choice("ctrl")) != _READY:
            raise MagnetError(f"ctrl={s} not {_READY} for {action} {self}")


class MagnetCollection(slac_devices.BaseModel):
    magnets: Dict[str, Magnet]

    @field_validator("magnets", mode="before")
    def validate_magnets(cls, v):
        rv = {}
        for n, m in v.items():
            if not isinstance(m, Magnet):
                try:
                    m = Magnet(n)
                except slac_devices.element.DeviceError as e:
                    pkdlog("skipping magnet={} error={}", n, e)
                    continue
            rv[n] = m
        return rv
