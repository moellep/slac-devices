"""Shared fixtures: a caproto soft IOC serving TEST:* PVs over Channel Access"""

from pykern.pkcollections import PKDict
import pytest

#: slac-db's DEV_CAMERA (slac_db.create.dummy): acquire choices and image size
_CAMERA = PKDict(acquire_choices=("Done", "Acquire"), n_col=50, n_row=65)

_ENUM_CHOICES = ("Off", "On", "Fault")

#: seconds to wait for the IOC to answer its first read
_IOC_START_TIMEOUT = 30

#: seconds TEST:SLOW takes to process a put
_PUT_DELAY = 0.5

#: seconds TEST:STALL* take to answer a read
_STALL_DELAY = 1.5


@pytest.fixture(scope="module")
def ioc():
    """Run the IOC for one test module

    Returns:
        PKDict: ``camera``, ``enum_choices``, ``put_delay`` and ``stall_delay``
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
        enum = pvproperty(
            name="TEST:ENUM",
            value="On",
            enum_strings=_ENUM_CHOICES,
            dtype=ChannelType.ENUM,
        )
        float = pvproperty(name="TEST:FLOAT", value=1.5)
        int = pvproperty(name="TEST:INT", value=7)
        slow = pvproperty(name="TEST:SLOW", value=0)
        stall1 = pvproperty(name="TEST:STALL1", value=0, get=_stall)
        stall2 = pvproperty(name="TEST:STALL2", value=0, get=_stall)
        stall3 = pvproperty(name="TEST:STALL3", value=0, get=_stall)
        string = pvproperty(name="TEST:STRING", value="hello", dtype=ChannelType.STRING)
        wave = pvproperty(name="TEST:WAVE", value=[1.0, 2.0, 3.0], max_length=3)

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
