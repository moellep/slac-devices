"""Shared fixtures: a caproto soft IOC serving TEST:* PVs over Channel Access"""

from pykern.pkcollections import PKDict
import pytest

#: slac-db's DEV_CAMERA (slac_db.create.dummy): enum choices, image size,
#: values and seconds between frames while acquiring
_CAMERA = PKDict(
    acquire_choices=("Done", "Acquire"),
    frame_period=0.05,
    n_col=50,
    n_row=65,
    orient_choices=("Positive", "Negative"),
    ref_rate=10,
    ref_rate_vme=30,
    resolution=12,
    sys_type_choices=("VME", "LinuxRT"),
)

_ENUM_CHOICES = ("Off", "On", "Fault")

#: slac-db's DEV_MAGNET (slac_db.create.dummy): ctrl choices and limits.
#: TRIM and PERTURB set BACT to BDES (at most bmax) and return ctrl to
#: Ready; other commands leave ctrl at the command until Ready is put.
_MAGNET = PKDict(
    bmax=10.0,
    bmin=-10.0,
    ctrl_choices=(
        "Ready",
        "TRIM",
        "PERTURB",
        "BCON_TO_BDES",
        "SAVE_BDES",
        "LOAD_BDES",
        "UNDO_BDES",
        "DAC_ZERO",
        "CALIB",
        "STDZ",
        "RESET",
        "TURN_OFF",
        "TURN_ON",
        "DEGAUSS",
    ),
    trims=("TRIM", "PERTURB"),
)

#: seconds to wait for the IOC to answer its first read
_IOC_START_TIMEOUT = 30

#: seconds TEST:SLOW takes to process a put
_PUT_DELAY = 0.5

#: seconds TEST:STALL* take to answer a read
_STALL_DELAY = 1.5


@pytest.fixture
def dummy_db(monkeypatch, tmp_path):
    """slac-db's dummy device db (DEV_CAMERA), built in a temporary directory

    ``slac_db.create.dummy_db`` writes into slac-db's package data, so point
    that at the temporary directory while it runs.
    """
    import slac_db.config
    import slac_db.create
    import slac_db.device

    p = slac_db.device._db_path
    slac_db.device._meta = None
    with monkeypatch.context() as m:
        m.setattr(
            slac_db.config,
            "package_data",
            lambda: tmp_path,
        )
        slac_db.create.dummy_db()
    yield
    slac_db.device._meta = None
    slac_db.device._db_path = p


@pytest.fixture(scope="module")
def ioc():
    """Run the IOC for one test module

    Returns:
        PKDict: ``camera``, ``enum_choices``, ``magnet``, ``put_delay`` and
            ``stall_delay``
    """
    from slicops import unit_util
    import epics
    import multiprocessing
    import os

    e = {k: v for k, v in os.environ.items() if k.startswith("EPICS_")}
    try:
        with unit_util.random_epics_ports():
            # POSIT: libca reads EPICS_CA_* when its context is created
            epics.ca.finalize_libca()
            # spawn, not fork: earlier tests may have started pyepics threads
            p = multiprocessing.get_context("spawn").Process(target=_run_ioc)
            p.start()
            try:
                epics.ca.initialize_libca()
                _wait_for_ioc()
                yield PKDict(
                    camera=_CAMERA,
                    enum_choices=_ENUM_CHOICES,
                    magnet=_MAGNET,
                    put_delay=_PUT_DELAY,
                    stall_delay=_STALL_DELAY,
                )
            finally:
                _destroy_channels()
                epics.ca.finalize_libca()
                p.kill()
                p.join()
    finally:
        # Leave a context with the original settings for later tests
        for k in [k for k in os.environ if k.startswith("EPICS_")]:
            del os.environ[k]
        os.environ.update(e)
        epics.ca.initialize_libca()


def _destroy_channels():
    """Destroy channels tests left open, before libca is finalized

    A pyepics PV collected after finalize_libca crashes the process.
    """
    from slac_devices import _channel
    import gc

    with _channel._channels_lock:
        c = list(_channel._channels)
    for x in c:
        x.destroy()
    gc.collect()


def _run_ioc():
    from caproto import ChannelType
    from caproto.server import PVGroup, pvproperty, run
    import asyncio

    async def _stall(group, instance):
        await asyncio.sleep(_STALL_DELAY)
        return instance.value

    class _Group(PVGroup):
        #: frames published while acquiring
        frame = 0

        camera_acquire = pvproperty(
            name="13SIM1:cam1:Acquire",
            value=_CAMERA.acquire_choices[0],
            enum_strings=_CAMERA.acquire_choices,
            dtype=ChannelType.ENUM,
        )
        camera_image = pvproperty(
            name="13SIM1:image1:ArrayData",
            value=[float(i) for i in range(_CAMERA.n_row * _CAMERA.n_col)],
            max_length=_CAMERA.n_row * _CAMERA.n_col,
        )
        camera_n_bits = pvproperty(name="13SIM1:cam1:N_OF_BITS", value=12)
        camera_n_col = pvproperty(name="13SIM1:cam1:SizeX", value=_CAMERA.n_col)
        camera_n_row = pvproperty(name="13SIM1:cam1:SizeY", value=_CAMERA.n_row)
        camera_orient_x = pvproperty(
            name="13SIM1:X_ORIENT",
            value=_CAMERA.orient_choices[0],
            enum_strings=_CAMERA.orient_choices,
            dtype=ChannelType.ENUM,
        )
        camera_orient_y = pvproperty(
            name="13SIM1:Y_ORIENT",
            value=_CAMERA.orient_choices[0],
            enum_strings=_CAMERA.orient_choices,
            dtype=ChannelType.ENUM,
        )
        camera_ref_rate = pvproperty(
            name="13SIM1:cam1:ArrayRate_RBV", value=_CAMERA.ref_rate
        )
        camera_ref_rate_vme = pvproperty(
            name="13SIM1:FRAME_RATE", value=_CAMERA.ref_rate_vme
        )
        camera_resolution = pvproperty(
            name="13SIM1:RESOLUTION", value=_CAMERA.resolution
        )
        camera_sys_type = pvproperty(
            name="13SIM1:SYS_TYPE",
            value=_CAMERA.sys_type_choices[0],
            enum_strings=_CAMERA.sys_type_choices,
            dtype=ChannelType.ENUM,
        )
        enum = pvproperty(
            name="TEST:ENUM",
            value="On",
            enum_strings=_ENUM_CHOICES,
            dtype=ChannelType.ENUM,
        )
        float = pvproperty(name="TEST:FLOAT", value=1.5)
        magnet_bact = pvproperty(name="TEST:MAGNET:BACT", value=0.0)
        magnet_bcon = pvproperty(name="TEST:MAGNET:BCON", value=0.0)
        magnet_bctrl = pvproperty(name="TEST:MAGNET:BCTRL", value=0.0)
        magnet_bdes = pvproperty(name="TEST:MAGNET:BDES", value=0.0)
        magnet_bmax = pvproperty(name="TEST:MAGNET:BMAX", value=_MAGNET.bmax)
        magnet_bmin = pvproperty(name="TEST:MAGNET:BMIN", value=_MAGNET.bmin)
        magnet_ctrl = pvproperty(
            name="TEST:MAGNET:CTRL",
            value=_MAGNET.ctrl_choices[0],
            enum_strings=_MAGNET.ctrl_choices,
            dtype=ChannelType.ENUM,
        )
        int = pvproperty(name="TEST:INT", value=7)
        slow = pvproperty(name="TEST:SLOW", value=0)
        stall1 = pvproperty(name="TEST:STALL1", value=0, get=_stall)
        stall2 = pvproperty(name="TEST:STALL2", value=0, get=_stall)
        stall3 = pvproperty(name="TEST:STALL3", value=0, get=_stall)
        string = pvproperty(name="TEST:STRING", value="hello", dtype=ChannelType.STRING)
        wave = pvproperty(name="TEST:WAVE", value=[1.0, 2.0, 3.0], max_length=3)

        @camera_acquire.scan(period=_CAMERA.frame_period)
        async def camera_acquire(self, instance, async_lib):
            # while acquiring, each frame is every pixel set to the frame number
            if instance.value != _CAMERA.acquire_choices[1]:
                return
            self.frame += 1
            await self.camera_image.write(
                [float(self.frame)] * (_CAMERA.n_row * _CAMERA.n_col)
            )

        @magnet_ctrl.putter
        async def magnet_ctrl(self, instance, value):
            if value not in _MAGNET.trims:
                return value
            await self.magnet_bact.write(min(self.magnet_bdes.value, _MAGNET.bmax))
            return _MAGNET.ctrl_choices[0]

        @slow.putter
        async def slow(self, instance, value):
            await asyncio.sleep(_PUT_DELAY)
            return value

    run(_Group(prefix="").pvdb, interfaces=["127.0.0.1"], log_pv_names=False)


def _wait_for_ioc():
    """Return once the IOC answers a read, so tests do not depend on how long it takes to start"""
    from slac_devices import _channel
    import time

    c = _channel.Channel("TEST:FLOAT")
    try:
        d = time.monotonic() + _IOC_START_TIMEOUT
        while True:
            try:
                c.get(timeout=1)
                return
            except _channel.ChannelError:
                if time.monotonic() > d:
                    raise AssertionError(
                        f"IOC did not answer within {_IOC_START_TIMEOUT}s"
                    )
    finally:
        c.destroy()
