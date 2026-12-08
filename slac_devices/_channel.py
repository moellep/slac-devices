"""One named EPICS value, read and written without knowing the protocol

Private to slac-devices: `slac_devices.element` uses it; other packages
reach EPICS through devices.

For now every channel uses Channel Access through pyepics, in a narrow way
that avoids the monitors and caches pyepics creates by default:

- each channel is one ``epics.PV(auto_monitor=False)``, created on first use;
- every `Channel.get` reads from the IOC; pyepics keeps its usual copy of the
  last value read, which `clear_cache` drops for callers that need it
  (slac-timing's buffers);
- a read that times out does not leave pyepics waiting on its old request;
- a monitor exists only between `Channel.monitor` and `Channel.monitor_stop`;
- ``caget``, ``caput`` and ``caget_many`` are never called.

pyepics is imported the first time a channel is used, not when this module is
imported.
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdexc, pkdlog, pkdp
import threading
import weakref

#: open channels, for `channels`
_channels = weakref.WeakSet()

#: guards `_channels`
_channels_lock = threading.Lock()

# POSIT: these match pyepics 3.5.9's defaults, so device code keeps the
# timeouts it had with epics.PV. Nothing checks that they stay in step.

#: seconds to wait for a connection (pyepics' ``ca.DEFAULT_CONNECTION_TIMEOUT``)
_CONNECT_TIMEOUT = 2.0

#: seconds to wait for enum choices (pyepics' ``PV.get_ctrlvars`` default)
_CTRLVARS_TIMEOUT = 5.0

#: seconds to wait for a put with ``wait=True`` to finish processing (pyepics' ``PV.put`` default)
_PUT_TIMEOUT = 30.0

# Reads with timeout=None use pyepics' default, 1 + log10(element count)
# seconds; get_many repeats that formula for its batch deadline.


class Channel:
    """One named EPICS value

    Nothing is sent to EPICS until the channel is first used.

    Attributes:
        name (str): PV name, e.g. ``WIRE:IN20:561:MOTR``
    """

    def __init__(self, name):
        self.name = name
        self._callback = None
        self._choices = None
        self._destroyed = False
        self._lock = threading.Lock()
        self._monitor_enum_index = False
        self._monitor_pv = None
        self._pv = None
        self._timestamp = None
        with _channels_lock:
            _channels.add(self)

    @property
    def connected(self):
        """True if the channel has been used and is connected

        Returns:
            bool: connection state
        """
        return bool(self._pv is not None and self._pv.connected)

    def destroy(self):
        """Stop any monitor and disconnect

        The channel can't be used after this.
        """
        with self._lock:
            if self._destroyed:
                return
            self._destroyed = True
            p = self._pv
            self._pv = None
        self.monitor_stop()
        with _channels_lock:
            _channels.discard(self)
        if p is not None:
            p.disconnect()

    def get(self, timeout=None, enum_index=False):
        """Read the current value from the IOC

        Args:
            timeout (float): seconds to wait for the connection, then for the
                value [a fixed connect default, then a read default that
                grows with the value's size]
            enum_index (bool): return an enum's index, not its choice string [False]
        Returns:
            object: number, str, enum choice string (or index), or numpy array
        """
        p = self._connected_pv(timeout)
        m = None
        try:
            m = p.get_with_metadata(timeout=timeout, use_monitor=False)
        finally:
            if m is None:
                _clear_pending(p.pvname)
        if m is None or m.get("value") is None:
            raise ChannelTimeoutError(f"get timed out {self}")
        self._timestamp = m.get("timestamp")
        return self._fixup_read(m["value"], p, timeout, enum_index)

    def get_choices(self, timeout=None):
        """Enum choice strings, or an empty tuple if the value is not an enum

        Connects and reads them the first time; later calls return them
        without I/O.

        Args:
            timeout (float): seconds to wait for the choices once connected [`_CTRLVARS_TIMEOUT`]
        Returns:
            tuple: choice strings in index order
        """
        if self._choices is not None:
            return self._choices
        return self._read_choices(self._connected_pv(None), timeout)

    def monitor(self, callback, enum_index=False):
        """Call callback on value and connection changes until `monitor_stop`

        The argument to the callback is a `PKDict` with ``channel`` and one of:
            value (object): the new value, as `get` would return it
            connected (bool): the new connection state

        Callbacks run on the EPICS client library's thread: they must not
        call `get` or `put`.

        Args:
            callback (callable): accepts one `PKDict`
            enum_index (bool): pass an enum's index, not its choice string [False]
        """
        import epics

        with self._lock:
            self._assert_not_destroyed()
            if self._callback is not None:
                raise AssertionError(f"already monitoring {self}")
            self._callback = callback
            self._monitor_enum_index = enum_index
        # Not under self._lock: if the CA channel is already connected,
        # epics.PV calls _on_connection before returning, which takes the lock.
        # form="ctrl" puts enum_strs in each update, so _on_value can map
        # enum indexes without a CA call on the callback thread.
        p = epics.PV(
            self.name,
            auto_monitor=True,
            callback=self._on_value,
            connection_callback=self._on_connection,
            connection_timeout=_CONNECT_TIMEOUT,
            form="ctrl",
        )
        with self._lock:
            if self._callback is callback and self._monitor_pv is None:
                self._monitor_pv = p
                return
        # monitor_stop or destroy ran while the PV was being created
        p.disconnect()

    def monitor_stop(self):
        """Stop monitoring; does nothing if not monitoring"""
        with self._lock:
            self._callback = None
            p = self._monitor_pv
            self._monitor_pv = None
        if p is not None:
            p.disconnect()

    @property
    def monitoring(self):
        """True between `monitor` and `monitor_stop`

        Returns:
            bool: monitor state
        """
        return self._callback is not None

    def put(self, value, wait=True, timeout=None):
        """Write value

        Args:
            value (object): number, str, enum choice string, or sequence
            wait (bool): if True, return after the IOC finishes processing the put [True]
            timeout (float): seconds to wait for processing when ``wait`` [`_PUT_TIMEOUT`]
        """
        import epics

        if timeout is None:
            timeout = _PUT_TIMEOUT
        p = self._connected_pv(None)
        if isinstance(value, str) and (c := self._read_choices(p, None)):
            if value not in c:
                raise ChannelPutError(f"value={value} not in choices={c} {self}")
            value = c.index(value)
        try:
            r = p.put(value, wait=wait, timeout=timeout)
        except (epics.ca.CASeverityException, epics.ca.ChannelAccessException) as e:
            raise ChannelPutError(f"put error={e} value={value} {self}") from e
        if r is None:
            raise ChannelTimeoutError(f"disconnected on put {self}")
        if r < 0:
            raise ChannelTimeoutError(f"put did not complete in {timeout}s {self}")

    @property
    def timestamp(self):
        """IOC timestamp of the last value from `get` or a monitor update

        Returns:
            float: POSIX seconds, or None before the first value
        """
        return self._timestamp

    def __repr__(self):
        return f"<Channel {self.name}>"

    def _assert_not_destroyed(self):
        if self._destroyed:
            raise AssertionError(f"destroyed {self}")

    def _choice(self, choices, index):
        if not 0 <= index < len(choices):
            raise ChannelError(f"enum index={index} not in choices={choices} {self}")
        return choices[index]

    def _connected_pv(self, timeout):
        """Wait for the connection: timeout None means `_CONNECT_TIMEOUT`"""
        if timeout is None:
            timeout = _CONNECT_TIMEOUT
        p = self._pv_create()
        if not p.wait_for_connection(timeout=timeout):
            raise ChannelTimeoutError(f"connect timed out after {timeout}s {self}")
        return p

    def _fixup_read(self, raw, pv, timeout, enum_index):
        if not (c := self._read_choices(pv, timeout)):
            return raw
        # Validates the index even when it is returned
        v = self._choice(c, raw)
        return raw if enum_index else v

    def _on_connection(self, conn=None, **kwargs):
        # Called on pyepics' CA thread, which does not report exceptions
        # usefully: log here with context, then re-raise (as slicops does)
        try:
            self._run_callback(connected=bool(conn))
        except Exception as e:
            pkdlog("error={} {} stack={}", e, self, pkdexc())
            raise

    def _on_value(self, value=None, enum_strs=None, timestamp=None, **kwargs):
        # See _on_connection
        try:
            self._timestamp = timestamp
            if enum_strs:
                self._choices = tuple(enum_strs)
                # Validates the index even when it is passed on
                c = self._choice(self._choices, value)
                if not self._monitor_enum_index:
                    value = c
            self._run_callback(value=value)
        except Exception as e:
            pkdlog("error={} {} stack={}", e, self, pkdexc())
            raise

    def _pv_create(self):
        """Create the PV, which starts connecting, without waiting"""
        import epics

        with self._lock:
            self._assert_not_destroyed()
            if self._pv is None:
                self._pv = epics.PV(
                    self.name, auto_monitor=False, connection_timeout=_CONNECT_TIMEOUT
                )
            return self._pv

    def _read_choices(self, pv, timeout):
        """Read enum choices once: timeout None means `_CTRLVARS_TIMEOUT`"""
        import epics

        if self._choices is not None:
            return self._choices
        if epics.ca.field_type(pv.chid) != epics.dbr.ENUM:
            self._choices = ()
            return self._choices
        m = None
        try:
            m = pv.get_ctrlvars(
                timeout=_CTRLVARS_TIMEOUT if timeout is None else timeout
            )
        finally:
            if m is None:
                _clear_pending(pv.pvname)
        if not m or "enum_strs" not in m:
            raise ChannelTimeoutError(f"enum choices read timed out {self}")
        self._choices = tuple(m["enum_strs"])
        return self._choices

    def _run_callback(self, **kwargs):
        with self._lock:
            c = self._callback
        if c is not None:
            c(PKDict(channel=self, **kwargs))


class ChannelError(RuntimeError):
    """A channel could not be read or written"""

    pass


class ChannelPutError(ChannelError):
    """A put was rejected, e.g. a value the PV can't take"""

    pass


class ChannelTimeoutError(ChannelError):
    """A connection, read or put did not finish in time"""

    pass


def channels():
    """Channels that are open (created and not destroyed), for diagnostics

    Returns:
        list: `PKDict` with ``name``, ``connected`` and ``monitoring``, sorted by name
    """
    with _channels_lock:
        c = list(_channels)
    return sorted(
        (
            PKDict(name=x.name, connected=x.connected, monitoring=x.monitoring)
            for x in c
        ),
        key=lambda x: x.name,
    )


def clear_cache(names):
    """Drop the client library's cached copy of the last value read for each name

    Only needed for Channel Access; for other protocols this does nothing.

    The Channel Access client keeps the last value read for the life of the
    process, one per PV name. For a fixed set of PVs that is bounded and does
    no harm, so regular device access does not need this. It is for code that
    reads many distinct waveform PVs over a long run, such as slac-timing's
    rotating ``HST<n>`` buffers, where those copies add up to a leak.

    Reads still in flight are left alone. Even so, this can be dangerous with
    multiple threads: the cached copy is shared by every user of the same name
    in the process, so a thread that has received a reply but not yet
    collected it loses the reply and its read fails. Call it only for PVs no
    other thread is reading.

    Args:
        names (iterable): PV names
    """
    for n in names:
        _clear_get_results(n, include_pending=False)


def get_many(names, timeout=None, none_on_error=False):
    """Read several values in parallel, fresh from the IOCs

    The channels are created for this call and destroyed after it.

    Args:
        names (iterable): PV names
        timeout (float): seconds to wait for all connections, then again for
            all values [a fixed connect default, then a read default that
            grows with the largest value's size]
        none_on_error (bool): return None for a PV that fails, instead of raising [False]
    Returns:
        list: values in the order of names, as `Channel.get` returns them
    """
    import epics
    import math
    import time

    names = list(names)
    # POSIT: pyepics keeps one get result per PV name (see _clear_get_results),
    # so two channels for the same name in one batch would clobber each other.
    u = list(dict.fromkeys(names))
    if len(u) < len(names):
        v = dict(zip(u, get_many(u, timeout=timeout, none_on_error=none_on_error)))
        return [v[n] for n in names]

    def _deadline(default):
        return time.monotonic() + (default if timeout is None else timeout)

    def _each(func, items, deadline):
        for x in items:
            if x is None:
                yield None
                continue
            try:
                yield func(x, max(deadline - time.monotonic(), 0.0))
            except ChannelError:
                if not none_on_error:
                    raise
                yield None

    c = [Channel(n) for n in names]
    # names requested and not yet collected; see _get_complete
    pending = set()
    try:
        # Start every connection before waiting on any
        for x in c:
            x._pv_create()
        p = list(_each(lambda x, t: x._connected_pv(t), c, _deadline(_CONNECT_TIMEOUT)))
        for x in p:
            if x is not None:
                epics.ca.get(x.chid, wait=False)
                pending.add(x.pvname)
        return list(
            _each(
                lambda x, t: _get_complete(x[0], x[1], t, pending),
                (None if y is None else (x, y) for x, y in zip(c, p)),
                # pyepics' read timeout for the largest value, for the whole batch.
                # POSIT: same formula as pyepics 3.5.9 ca.get_complete's default
                _deadline(
                    max(
                        (
                            1.0 + math.log10(max(1, epics.ca.element_count(x.chid)))
                            for x in p
                            if x is not None
                        ),
                        default=1.0,
                    ),
                ),
            ),
        )
    finally:
        # An error ended the batch before these were collected
        for n in pending:
            _clear_pending(n)
        for x in c:
            x.destroy()


def _clear_get_results(pvname, include_pending):
    """Drop pyepics' get results for pvname: completed ones, and pending ones if include_pending

    pyepics keeps them in ``epics.ca._cache[context][pvname].get_results``;
    see `clear_cache` and `_clear_pending`.
    """
    import epics

    # POSIT: pyepics shares one cache entry per (context, pvname) with any
    # other user of the same name in this process.
    # POSIT: pyepics 3.5.9 internals, not public API: get_cache returns an
    # entry with a lock and get_results, a defaultdict of one-item lists
    # holding GET_PENDING while a read is in flight. test_clear_cache and
    # test_get_stalled_clears_pending catch some changes to this layout, not all.
    if (e := epics.ca.get_cache(pvname)) is None:
        return
    with e.lock:
        for k, v in list(e.get_results.items()):
            if include_pending or v[0] is not epics.ca.GET_PENDING:
                del e.get_results[k]


def _clear_pending(pvname):
    """Drop pyepics' record of a read that timed out

    Otherwise pyepics marks the read pending, and the next read of pvname
    waits for the old reply instead of asking again; if that reply never
    comes, every later read times out.
    """
    _clear_get_results(pvname, include_pending=True)


def _get_complete(channel, pv, timeout, pending):
    import epics

    v = None
    try:
        v = epics.ca.get_complete(pv.chid, timeout=timeout)
    finally:
        pending.discard(pv.pvname)
        if v is None:
            _clear_pending(pv.pvname)
    if v is None:
        raise ChannelTimeoutError(f"get timed out {channel}")
    return channel._fixup_read(v, pv, timeout, False)
