"""Process variables for device `PVSet` fields, with pyepics' interface

Device code calls ``get``, ``put``, ``get_ctrlvars`` and the callback methods
the way it called ``epics.PV`` (through slac-tools' ``LazyPV``). `PV` keeps
that interface and pyepics' return conventions (None when a read or write
fails), but reads and writes through `slac_devices._channel.Channel`, so device
code no longer uses pyepics directly.

Differences from ``epics.PV``:

- every `PV.get` reads from the IOC; ``use_monitor`` and ``as_numpy`` are
  accepted and have no effect (arrays are always numpy arrays);
- `PV.get_ctrlvars` returns only ``enum_strs``, the one control value devices use;
- `PV.put` returns 1 on success and None on any failure;
- callbacks get an enum's value as its choice string, not its index.

Temporary: this keeps the device classes' ``controls_information.PVs`` API
working while they move to `slac_devices.element` accessors, which hold a
`Channel` directly. Remove it when no device class uses `PVSet`.
"""

from pykern.pkdebug import pkdc, pkdexc, pkdlog, pkdp
import slac_devices._channel
import threading


class PV:
    """One device process variable, connected on first use

    Attributes:
        pvname (str): PV name, e.g. ``WIRE:IN20:561:MOTR``
    """

    def __init__(self, pvname):
        self._callbacks = {}
        self._channel = None
        self._lock = threading.Lock()
        self._monitoring = False
        self._pvname = pvname

    def add_callback(self, callback, index=None, **kwargs):
        """Call callback on each value change

        The callback is called with keyword arguments ``pvname``, ``value``,
        ``char_value`` and ``timestamp``, plus kwargs.

        Args:
            callback (callable): accepts the keyword arguments above
            index (int): key in `callbacks` [next unused, starting at 1]
        Returns:
            int: index, for `remove_callback`
        """
        c = self._channel_create()
        with self._lock:
            if index is None:
                index = 1 + max(self._callbacks.keys(), default=0)
            self._callbacks[index] = (callback, kwargs)
            m = not self._monitoring
            self._monitoring = True
        if m:
            c.monitor(self._on_update)
        return index

    @property
    def callbacks(self):
        """Callbacks added with `add_callback`

        Returns:
            dict: index to ``(callback, kwargs)``
        """
        return self._callbacks

    def disconnect(self):
        """Remove all callbacks and disconnect; the next use reconnects"""
        with self._lock:
            c = self._channel
            self._callbacks = {}
            self._channel = None
            self._monitoring = False
        if c is not None:
            c.destroy()

    @property
    def enum_strs(self):
        """Enum choice strings

        Returns:
            tuple: choices, or None if not an enum or they can't be read
        """
        return (self.get_ctrlvars() or {}).get("enum_strs")

    def get(self, as_string=False, as_numpy=True, timeout=None, use_monitor=True):
        """Read the current value from the IOC

        Args:
            as_string (bool): return a str: an enum's choice, or the value converted [False]
            as_numpy (bool): ignored; arrays are always numpy arrays
            timeout (float): seconds to wait for the connection, then for the value
            use_monitor (bool): ignored; every read goes to the IOC
        Returns:
            object: value (an enum's index unless as_string), or None on failure
        """
        try:
            # pyepics returns an enum's index unless as_string
            v = self._channel_create().get(timeout=timeout, enum_index=not as_string)
        except slac_devices._channel.ChannelError as e:
            pkdc("error={} {}", e, self)
            return None
        return str(v) if as_string else v

    def get_ctrlvars(self, timeout=None):
        """Read control values

        Args:
            timeout (float): seconds to wait once connected [`Channel.get_choices` default]
        Returns:
            dict: ``enum_strs`` for an enum, empty otherwise; None on failure
        """
        try:
            c = self._channel_create().get_choices(timeout=timeout)
        except slac_devices._channel.ChannelError as e:
            pkdc("error={} {}", e, self)
            return None
        return {"enum_strs": c} if c else {}

    def put(self, value, wait=False, timeout=None):
        """Write value

        Args:
            value (object): number, str, enum index or choice string, or sequence
            wait (bool): if True, return after the IOC finishes processing [False]
            timeout (float): seconds to wait for processing when wait [`Channel.put` default]
        Returns:
            int: 1 on success, None on failure
        """
        try:
            self._channel_create().put(value, wait=wait, timeout=timeout)
        except slac_devices._channel.ChannelError as e:
            pkdlog("error={} value={} {}", e, value, self)
            return None
        return 1

    @property
    def pvname(self):
        """PV name

        Returns:
            str: name
        """
        return self._pvname

    def remove_callback(self, index):
        """Remove the callback added at index; stops monitoring after the last

        Args:
            index (int): from `add_callback`
        """
        with self._lock:
            self._callbacks.pop(index, None)
            if self._callbacks or not self._monitoring:
                return
            self._monitoring = False
            c = self._channel
        if c is not None:
            c.monitor_stop()

    @property
    def timestamp(self):
        """IOC timestamp of the last value read, reading one if there is none

        Returns:
            float: POSIX seconds, or None if no value could be read
        """
        c = self._channel_create()
        if c.timestamp is None:
            self.get()
        return c.timestamp

    def __eq__(self, other):
        if isinstance(other, PV):
            return self._pvname == other._pvname
        return NotImplemented

    def __hash__(self):
        return hash(self._pvname)

    def __repr__(self):
        return f"<PV {self._pvname}>"

    def _channel_create(self):
        with self._lock:
            if self._channel is None:
                self._channel = slac_devices._channel.Channel(self._pvname)
            return self._channel

    def _on_update(self, update):
        if "value" not in update:
            return
        with self._lock:
            c = list(self._callbacks.values())
        for f, k in c:
            f(
                pvname=self._pvname,
                value=update.value,
                char_value=str(update.value),
                timestamp=update.channel.timestamp,
                **k,
            )
