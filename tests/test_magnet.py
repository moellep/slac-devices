"""Test slac_devices.magnet with slac-db's DEV_MAGNET and the soft IOC in conftest.py

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""


def test_collection_skips_unusable(dummy_db):
    from pykern.pkunit import pkeq
    from slac_devices.magnet import MagnetCollection

    c = MagnetCollection(magnets={"DEV_CAMERA": {}, "DEV_MAGNET": {}})
    pkeq(["DEV_MAGNET"], list(c.magnets))


def test_command(ioc, dummy_db):
    from pykern.pkunit import pkeq, pkexcept
    from slac_devices.magnet import Magnet, MagnetError

    m = Magnet("DEV_MAGNET")
    try:
        pkeq(ioc.magnet.ctrl_choices, m.accessor("ctrl").choices)
        m.command(Magnet.RESET)
        pkeq(Magnet.RESET, m.get_choice("ctrl"))
        # TRIM needs Ready
        with pkexcept(MagnetError):
            m.command(Magnet.TRIM)
        with pkexcept(ValueError):
            m.command("NOT_A_COMMAND")
    finally:
        m.command(Magnet.READY)
        m.destroy()


def test_create_magnet_deprecated():
    from pykern.pkunit import pkeq, pkexcept
    from slac_devices import element, reader
    import pytest

    # create_device looks up the type in slac-db's real db, not the dummy
    with pytest.warns(DeprecationWarning):
        pkeq("SOL1B", reader.create_magnet(area="ignored", name="SOL1B").device_name)
    with pytest.warns(DeprecationWarning), pkexcept(element.DeviceError):
        reader.create_magnet(name="BPMDG001")


def test_meta(dummy_db):
    from pykern.pkunit import pkeq
    from slac_devices.magnet import Magnet

    m = Magnet("DEV_MAGNET")
    pkeq(0.108, m.meta.l_eff)
    pkeq("TEST:MAGNET:BDES", m.meta_dump().accessor.bdes)


def test_scan(ioc, dummy_db):
    from pykern.pkunit import pkeq
    from slac_devices.magnet import Magnet

    m = Magnet("DEV_MAGNET")
    try:
        b = []
        m.scan([1.0, -2.5, 3.0], function=lambda: b.append(m.get("bact")))
        pkeq([1.0, -2.5, 3.0], b)
        pkeq(Magnet.READY, m.get_choice("ctrl"))
    finally:
        m.destroy()


def test_set_bctrl(ioc, dummy_db):
    from pykern.pkunit import pkeq, pkexcept
    from slac_devices.magnet import Magnet, MagnetError

    m = Magnet("DEV_MAGNET")
    try:
        m.set_bctrl(2.5)
        pkeq(2.5, m.get("bctrl"))
        m.command(Magnet.RESET)
        with pkexcept(MagnetError):
            m.set_bctrl(1.0)
        pkeq(2.5, m.get("bctrl"))
    finally:
        m.command(Magnet.READY)
        m.destroy()


def test_set_bdes_timeout(ioc, dummy_db):
    from pykern.pkunit import pkexcept
    from slac_devices.magnet import Magnet, MagnetTimeoutError

    m = Magnet("DEV_MAGNET")
    try:
        # the IOC limits BACT to bmax
        with pkexcept(MagnetTimeoutError):
            m.set_bdes(ioc.magnet.bmax + 1, settle_timeout=0.5)
    finally:
        m.destroy()
