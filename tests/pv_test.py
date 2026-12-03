"""Test slac_devices.pv against a caproto soft IOC"""


def test_callbacks(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices.pv import PV
    import threading

    u = []
    e = threading.Event()

    def _callback(**kwargs):
        u.append(kwargs)
        if kwargs["value"] == 3.5:
            e.set()

    p = PV("TEST:FLOAT")
    try:
        i = p.add_callback(_callback, extra="x")
        pkeq(1, i)
        pkeq({1: (_callback, {"extra": "x"})}, p.callbacks)
        pkeq(1, p.put(3.5, wait=True))
        pkok(e.wait(timeout=5), "no 3.5 update in updates={}", u)
        pkeq("TEST:FLOAT", u[-1]["pvname"])
        pkeq("x", u[-1]["extra"])
        pkok(u[-1]["timestamp"], "missing timestamp in update={}", u[-1])
        p.remove_callback(i)
        pkeq({}, p.callbacks)
        pkeq(False, p._channel.monitoring)
    finally:
        p.put(1.5, wait=True)
        p.disconnect()


def test_disconnect_and_reuse(ioc):
    from pykern.pkunit import pkeq
    from slac_devices.pv import PV

    p = PV("TEST:FLOAT")
    pkeq(1.5, p.get())
    p.disconnect()
    pkeq(1.5, p.get())


def test_enum(ioc):
    from pykern.pkunit import pkeq
    from slac_devices.pv import PV

    p = PV("TEST:ENUM")
    # pyepics: index by default, choice with as_string
    pkeq(1, p.get())
    pkeq("On", p.get(as_string=True))
    pkeq(ioc.enum_choices, p.enum_strs)
    pkeq({"enum_strs": ioc.enum_choices}, p.get_ctrlvars(timeout=1))
    pkeq(1, p.put("Off", wait=True))
    pkeq(0, p.get())
    pkeq(1, p.put(1, wait=True))
    pkeq("On", p.get(as_string=True))
    pkeq(None, p.put("Maybe"))


def test_equality():
    from pykern.pkunit import pkeq, pkok
    from slac_devices.pv import PV

    pkeq(PV("A:B"), PV("A:B"))
    pkok(PV("A:B") != PV("A:C"), "different names compare equal")
    pkeq(1, len({PV("A:B"), PV("A:B")}))


def test_get(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices.pv import PV
    import numpy

    pkeq(1.5, PV("TEST:FLOAT").get())
    pkeq("1.5", PV("TEST:FLOAT").get(as_string=True))
    pkeq("hello", PV("TEST:STRING").get())
    w = PV("TEST:WAVE").get(as_numpy=True, use_monitor=False)
    pkok(isinstance(w, numpy.ndarray), "expected ndarray, got type={}", type(w))
    pkeq({}, PV("TEST:FLOAT").get_ctrlvars())
    pkeq(None, PV("TEST:FLOAT").enum_strs)


def test_import_does_not_load_epics():
    from pykern.pkunit import pkeq
    import subprocess
    import sys

    pkeq(
        "False False\n",
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys\n"
                + "import slac_devices.element, slac_devices.reader, slac_devices.ict, slac_devices.toroid\n"
                + "print('epics' in sys.modules, 'slac_tools' in sys.modules)\n",
            ],
            capture_output=True,
            check=True,
            text=True,
        ).stdout,
    )


def test_missing(ioc):
    from pykern.pkunit import pkeq
    from slac_devices.pv import PV

    p = PV("TEST:MISSING")
    pkeq(None, p.get(timeout=0.5))
    pkeq(None, p.get_ctrlvars())
    pkeq(None, p.enum_strs)
    pkeq(None, p.put(1))


def test_put_wait_timeout(ioc):
    from pykern.pkunit import pkeq
    from slac_devices.pv import PV

    pkeq(None, PV("TEST:SLOW").put(1, wait=True, timeout=ioc.put_delay / 5))


def test_pvset_round_trip():
    from pykern.pkunit import pkeq, pkok
    from slac_devices.device import PVSet
    from slac_devices.pv import PV

    class _Set(PVSet):
        a: PV

    s = _Set(a="TEST:FLOAT")
    pkok(isinstance(s.a, PV), "expected PV, got type={}", type(s.a))
    pkeq({"a": "TEST:FLOAT"}, s.model_dump())
    pkeq(s, _Set(**s.model_dump()))


def test_timestamp(ioc):
    from pykern.pkunit import pkok
    from slac_devices.pv import PV
    import time

    t = PV("TEST:FLOAT").timestamp
    pkok(t and abs(time.time() - t) < 60, "timestamp={} not recent", t)
