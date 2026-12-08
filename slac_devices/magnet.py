"""Magnets (quadrupoles, correctors, bends, solenoids), looked up by name in slac-db

Read and write plain values with ``magnet.get(name)`` /
``magnet.put(name, value)``, e.g. ``get("bact")``, ``put("bdes", 1.0)``.
Issue a ``ctrl`` command with ``magnet.command(Magnet.TRIM)`` (or
``PERTURB``, ``DEGAUSS``, ...); a magnet's IOC lists the ones it supports
in ``magnet.accessor("ctrl").choices``.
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

    # ``ctrl`` choices: commands for `command`, and READY when idle
    # POSIT: same strings as the magnet IOCs' CTRL enum
    BCON_TO_BDES = "BCON_TO_BDES"
    CALIB = "CALIB"
    DAC_ZERO = "DAC_ZERO"
    DEGAUSS = "DEGAUSS"
    LOAD_BDES = "LOAD_BDES"
    PERTURB = "PERTURB"
    READY = "Ready"
    REQUIRED_ACCESSORS = ("bact", "bdes", "ctrl")
    RESET = "RESET"
    SAVE_BDES = "SAVE_BDES"
    STDZ = "STDZ"
    TRIM = "TRIM"
    TURN_OFF = "TURN_OFF"
    TURN_ON = "TURN_ON"
    UNDO_BDES = "UNDO_BDES"

    #: commands that need the magnet to be READY first
    _NEED_READY = frozenset((CALIB, DAC_ZERO, PERTURB, STDZ, TRIM))

    def command(self, name):
        """Issue a ``ctrl`` command, e.g. ``command(Magnet.TRIM)``

        Args:
            name (str): a command constant, e.g. `TRIM`, `DEGAUSS`
        Raises:
            ValueError: the magnet's IOC has no such command
            MagnetError: ``name`` needs the magnet to be `READY` and it isn't
        """
        c = self.accessor("ctrl").choices
        if name not in c:
            raise ValueError(f"command={name} not in ctrl choices={c} {self}")
        if name in self._NEED_READY:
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
        self.command(self.TRIM)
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
        if (s := self.get_choice("ctrl")) != self.READY:
            raise MagnetError(f"ctrl={s} not {self.READY} for {action} {self}")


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
