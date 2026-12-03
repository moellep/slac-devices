"""Test slac_devices.element against the soft IOC in conftest.py

Adapted from slicops.device

:copyright: Copyright (c) 2024 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
:license: http://github.com/slaclab/slicops/LICENSE
"""

import pytest


@pytest.fixture
def dummy_db(monkeypatch):
    """slac-db's dummy device db (DEV_CAMERA), built in the work dir

    ``slac_db.create.dummy_db`` writes into slac-db's package data, so point
    that at the work dir while it runs.
    """
    from pykern import pkunit
    import pathlib
    import slac_db.config
    import slac_db.create
    import slac_db.device

    p = slac_db.device._db_path
    slac_db.device._meta = None
    with monkeypatch.context() as m:
        m.setattr(
            slac_db.config, "package_data", lambda: pathlib.Path(pkunit.empty_work_dir())
        )
        slac_db.create.dummy_db()
    yield
    slac_db.device._meta = None
    slac_db.device._db_path = p


def test_basic(ioc, dummy_db):
    from pykern.pkunit import pkeq, pkexcept
    from slac_devices import element

    d = element.Device("DEV_CAMERA")
    try:
        pkeq((ioc.camera.n_row, ioc.camera.n_col), d.get("image").shape)
        # An enum accessor with py_type int gives the index
        pkeq(0, d.get("acquire"))
        pkeq(ioc.camera.acquire_choices, d.accessor("acquire").choices)
        pkeq((), d.accessor("n_col").choices)
        pkeq("ca://13SIM1:cam1:Acquire", d.accessor("acquire").channel_address)
        d.put("acquire", 1)
        pkeq(1, d.get("acquire"))
        d.put("acquire", 0)
        with pkexcept(element.AccessorPutError):
            d.put("image", [1.0])
    finally:
        d.destroy()


def test_missing(ioc, dummy_db, monkeypatch):
    from pykern.pkunit import pkexcept
    from slac_devices import element

    monkeypatch.setattr(element, "_TIMEOUT", 0.5)
    d = element.Device("DEV_CAMERA")
    try:
        d.accessor("acquire").meta.cs_address = "13SIM1:cam1:MISSING"
        with pkexcept(element.DeviceError):
            d.get("acquire")
    finally:
        d.destroy()


def test_monitor(ioc, dummy_db):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import element
    import threading

    u = []
    e = threading.Event()

    def _monitor(update):
        u.append(update)
        if update.get("value") == 1:
            e.set()

    d = element.Device("DEV_CAMERA")
    try:
        a = d.accessor("acquire")
        a.monitor(_monitor)
        # get and put work while monitoring
        pkeq(0, a.get())
        a.put(1)
        pkok(e.wait(timeout=5), "no value=1 update in updates={}", u)
        pkeq(True, u[0].connected)
        pkeq(a, u[-1].accessor)
        a.monitor_stop()
        n = len(u)
        a.put(0)
        pkeq(0, a.get())
        pkeq(n, len(u))
    finally:
        d.destroy()


def test_monitor_image(ioc, dummy_db):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import element
    import threading

    u = []
    e = threading.Event()

    def _monitor(update):
        if "value" in update:
            u.append(update.value)
            e.set()

    d = element.Device("DEV_CAMERA")
    try:
        d.accessor("image").monitor(_monitor)
        pkok(e.wait(timeout=5), "no image update")
        pkeq((ioc.camera.n_row, ioc.camera.n_col), u[0].shape)
    finally:
        d.destroy()
