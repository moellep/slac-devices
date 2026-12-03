"""Test slac_devices._channel against a caproto soft IOC"""


def test_channels_registry(ioc):
    from pykern.pkunit import pkeq
    from slac_devices import _channel

    c = _channel.Channel("TEST:FLOAT")
    c.get()
    pkeq(
        [dict(name="TEST:FLOAT", connected=True, monitoring=False)],
        [dict(x) for x in _channel.channels() if x.name == "TEST:FLOAT"],
    )
    c.destroy()
    pkeq([], [x for x in _channel.channels() if x.name == "TEST:FLOAT"])


def test_clear_cache(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import _channel
    import epics

    c = _channel.Channel("TEST:WAVE")
    try:
        c.get()
        # pyepics keeps the last read until clear_cache
        pkok(
            epics.ca.get_cache("TEST:WAVE").get_results,
            "expected a cached read",
        )
        _channel.clear_cache(["TEST:WAVE", "TEST:NEVER_USED"])
        pkeq({}, dict(epics.ca.get_cache("TEST:WAVE").get_results))
        pkeq(False, c.monitoring)
        pkeq(None, c._pv._monref)
    finally:
        c.destroy()


def test_destroyed(ioc):
    from pykern.pkunit import pkexcept
    from slac_devices import _channel

    c = _channel.Channel("TEST:FLOAT")
    c.destroy()
    with pkexcept(AssertionError):
        c.get()


def test_get(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import _channel
    import numpy

    pkeq(1.5, _channel.Channel("TEST:FLOAT").get())
    pkeq(7, _channel.Channel("TEST:INT").get())
    pkeq("hello", _channel.Channel("TEST:STRING").get())
    pkeq("On", _channel.Channel("TEST:ENUM").get())
    pkeq(1, _channel.Channel("TEST:ENUM").get(enum_index=True))
    w = _channel.Channel("TEST:WAVE").get()
    pkok(isinstance(w, numpy.ndarray), "expected ndarray, got type={}", type(w))
    pkeq([1.0, 2.0, 3.0], w.tolist())


def test_get_many(ioc):
    from pykern.pkunit import pkeq
    from slac_devices import _channel

    v = _channel.get_many(["TEST:FLOAT", "TEST:ENUM", "TEST:WAVE"])
    pkeq(1.5, v[0])
    pkeq("On", v[1])
    pkeq([1.0, 2.0, 3.0], v[2].tolist())
    pkeq([], [x for x in _channel.channels() if x.name == "TEST:FLOAT"])


def test_get_many_duplicate_names(ioc):
    from pykern.pkunit import pkeq
    from slac_devices import _channel

    pkeq(
        [1.5, "On", 1.5, 1.5],
        _channel.get_many(
            (x for x in ["TEST:FLOAT", "TEST:ENUM", "TEST:FLOAT", "TEST:FLOAT"])
        ),
    )


def test_get_many_missing(ioc):
    from pykern.pkunit import pkexcept
    from slac_devices import _channel

    with pkexcept(_channel.ChannelTimeoutError):
        _channel.get_many(["TEST:FLOAT", "TEST:MISSING"], timeout=0.5)


def test_get_many_none_on_error(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import _channel
    import time

    t = time.monotonic()
    v = _channel.get_many(
        ["TEST:MISSING1", "TEST:FLOAT", "TEST:MISSING2", "TEST:ENUM"],
        timeout=0.5,
        none_on_error=True,
    )
    t = time.monotonic() - t
    pkeq([None, 1.5, None, "On"], v)
    # One deadline for the batch, not one timeout per missing PV
    pkok(t < 1.5, "get_many took {}s", t)


def test_get_many_stalled_reads(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import _channel
    import time

    s = time.monotonic()
    # caproto answers one circuit's reads in order, so the good PV goes first
    v = _channel.get_many(
        ["TEST:FLOAT", "TEST:STALL1", "TEST:STALL2", "TEST:STALL3"],
        none_on_error=True,
    )
    t = time.monotonic() - s
    try:
        pkeq([1.5, None, None, None], v)
        # Default read deadline for scalars is 1s for the batch, not 1s per value
        pkok(t < 2.0, "get_many took {}s", t)
    finally:
        # Let the server finish the stalled reads before the next test
        time.sleep(max(3 * ioc.stall_delay - (time.monotonic() - s), 0) + 0.5)


def test_get_missing(ioc):
    from pykern.pkunit import pkexcept
    from slac_devices import _channel

    with pkexcept(_channel.ChannelTimeoutError):
        _channel.Channel("TEST:MISSING").get(timeout=0.5)


def test_get_missing_default_timeout(ioc):
    from pykern.pkunit import pkexcept, pkok
    from slac_devices import _channel
    import time

    t = time.monotonic()
    with pkexcept(_channel.ChannelTimeoutError):
        _channel.Channel("TEST:MISSING").get()
    t = time.monotonic() - t
    # pyepics' connection timeout
    pkok(1.5 < t < 3.0, "default connect timeout took {}s, expected about 2", t)


def test_get_stalled_clears_pending(ioc):
    from pykern.pkunit import pkeq, pkexcept
    from slac_devices import _channel
    import epics
    import time

    s = time.monotonic()
    c = _channel.Channel("TEST:STALL1")
    try:
        c._connected_pv(None)
        with pkexcept(_channel.ChannelTimeoutError):
            c.get(timeout=ioc.stall_delay / 5)
        pkeq(
            [],
            [
                k
                for k, v in epics.ca.get_cache("TEST:STALL1").get_results.items()
                if v[0] is epics.ca.GET_PENDING
            ],
        )
    finally:
        c.destroy()
        # Let the server finish the stalled read before the next test
        time.sleep(max(ioc.stall_delay - (time.monotonic() - s), 0) + 0.5)


def test_monitor(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import _channel
    import threading

    u = []
    e = threading.Event()

    def _callback(update):
        u.append(update)
        if update.get("value") == "Fault":
            e.set()

    c = _channel.Channel("TEST:ENUM")
    try:
        c.monitor(_callback)
        pkeq(True, c.monitoring)
        c.put("Fault")
        pkok(e.wait(timeout=5), "no Fault update in updates={}", u)
        pkeq(True, u[0].connected)
        pkeq(c, u[-1].channel)
        c.monitor_stop()
        pkeq(False, c.monitoring)
        n = len(u)
        c.put("On")
        pkeq("On", c.get())
        pkeq(n, len(u))
    finally:
        c.destroy()


def test_monitor_enum_index(ioc):
    from pykern.pkunit import pkeq, pkok
    from slac_devices import _channel
    import threading

    u = []
    e = threading.Event()

    def _callback(update):
        u.append(update)
        if update.get("value") == 2:
            e.set()

    c = _channel.Channel("TEST:ENUM")
    try:
        c.monitor(_callback, enum_index=True)
        c.put("Fault")
        pkok(e.wait(timeout=5), "no index 2 update in updates={}", u)
    finally:
        c.put("On")
        c.destroy()


def test_put(ioc):
    from pykern.pkunit import pkeq
    from slac_devices import _channel

    c = _channel.Channel("TEST:FLOAT")
    c.put(2.5)
    pkeq(2.5, c.get())
    c.put(1.5)
    e = _channel.Channel("TEST:ENUM")
    pkeq(ioc.enum_choices, e.get_choices())
    e.put("Off")
    pkeq("Off", e.get())
    e.put("On")
    pkeq((), c.get_choices())


def test_put_bad_choice(ioc):
    from pykern.pkunit import pkexcept
    from slac_devices import _channel

    with pkexcept(_channel.ChannelPutError):
        _channel.Channel("TEST:ENUM").put("Maybe")


def test_put_wait(ioc):
    from pykern.pkunit import pkok
    from slac_devices import _channel
    import time

    c = _channel.Channel("TEST:SLOW")
    t = time.monotonic()
    c.put(1)
    t = time.monotonic() - t
    pkok(t >= ioc.put_delay * 0.8, "put returned after {}s, before processing", t)
    t = time.monotonic()
    c.put(0, wait=False)
    t = time.monotonic() - t
    pkok(t < ioc.put_delay * 0.8, "put without wait took {}s", t)


def test_put_wait_timeout(ioc):
    from pykern.pkunit import pkexcept
    from slac_devices import _channel

    with pkexcept(_channel.ChannelTimeoutError):
        _channel.Channel("TEST:SLOW").put(1, timeout=ioc.put_delay / 5)
