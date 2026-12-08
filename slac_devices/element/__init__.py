"""Basic device operations.

Adapted from slicops http://github.com/slaclab/slicops/

A `Device` is looked up by name in slac-db; its accessors are named control
system values, each holding a `slac_devices._channel.Channel`.

:copyright: Copyright (c) 2024 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
:license: http://github.com/slaclab/slicops/LICENSE
"""

from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdexc, pkdlog, pkdp
import slac_devices._channel
import threading

import slac_db.device

# TODO(robnagler) configure via device_db
_TIMEOUT = 5

_DEVICE_TYPE_FACTORY = {}


class AccessorPutError(RuntimeError):
    """This accessor is not writable"""

    pass


class DeviceError(RuntimeError):
    """Error communicating with accessor"""

    pass


class DeviceCollection(PKDict):
    def __init__(self, device_names):
        super().__init__({dn: Device(dn) for dn in device_names})


class Device:
    """Wrapper around physical device

    Attributes:
        name (str): name of device
        meta (slac_db.device_db.DeviceMeta): information about device
    """

    #: accessors slac-db must have for the device to be usable
    REQUIRED_ACCESSORS = ()

    def __init__(self, device_name):
        self.device_name = device_name
        self.meta = slac_db.device.build_device(device_name)
        m = [a for a in self.REQUIRED_ACCESSORS if a not in self.meta.accessor]
        if m:
            raise DeviceError(f"missing accessors={m} for device={device_name}")
        self._destroyed = False
        self._accessor = PKDict()
        self.connected = False

    def accessor(self, accessor_name):
        """Get `_Accessor` for more complex operations

        Args:
            accessor_name (str): control system independent name
        Returns:
            _Accessor: object holding control system state
        """
        if self._destroyed:
            raise AssertionError(f"destroyed {self}")
        return self._accessor.pksetdefault(
            accessor_name, lambda: _Accessor(self, accessor_name)
        )[accessor_name]

    def destroy(self):
        """Disconnect from accessors and remove state about device"""
        if self._destroyed:
            return
        self._destroyed = True
        x = list(self._accessor.values())
        self._accessor = PKDict()
        for a in x:
            a.destroy()

    def get(self, accessor_name):
        """Read from accessor

        Args:
            accessor_name (str):
        Returns:
            object: the value from the control system converted to a Python type
        """
        return self.accessor(accessor_name).get()

    def get_choice(self, accessor_name):
        """Value of an enum accessor as its choice string

        Args:
            accessor_name (str): enum accessor, e.g. ``ctrl``
        Returns:
            str: choice for the current value
        """
        v = self.get(accessor_name)
        return v if isinstance(v, str) else self.accessor(accessor_name).choices[v]

    def has_accessor(self, accessor_name):
        """Check whether device has accessor

        Args:
            accessor_name (str): control system independent name
        Returns:
            bool: True if accessor is found for device
        """
        return accessor_name in self.meta.accessor

    def meta_dump(self):
        """slac-db metadata as plain values, e.g. to save with a measurement

        Returns:
            PKDict: ``meta`` with ``accessor`` as ``{accessor_name: cs_address}``
        """
        return PKDict(
            self.meta,
            accessor=PKDict(
                {k: v.cs_address for k, v in sorted(self.meta.accessor.items())}
            ),
        )

    def put(self, accessor_name, value):
        """Set accessor to value

        Args:
            accessor_name (str): control system independent name
            value (object): Value to write to control system
        """
        return self.accessor(accessor_name).put(value)

    def __repr__(self):
        return f"<Device {self.device_name}>"


class _Accessor:
    """Container for a control system interface (CSI): value, metadata, and dynamic state

    Attributes:
        device (Device): object holding this accessor
        meta (PKDict): meta data about the accessor, e.g. cs_address, py_type, writable
    """

    def __init__(self, device, accessor_name):
        self.device = device
        self.accessor_name = accessor_name
        self.meta = device.meta.accessor[accessor_name]
        # Not in slac-db's accessors table yet. Stopgap to remove.
        self.meta.writable = True
        self._callback = None
        self._channel = None
        self._destroyed = False
        self._image_shape = None
        self._lock = threading.Lock()

    @property
    def channel_address(self):
        """Address for clients that connect on their own, such as PyDM widgets

        Returns:
            str: protocol and PV name, e.g. ``ca://WIRE:IN20:561:MOTR``
        """
        # POSIT: _channel speaks only Channel Access for now
        return "ca://" + self.meta.cs_address

    @property
    def choices(self):
        """Enum choice strings, in index order

        Returns:
            tuple: choices, or empty if the value is not an enum
        """
        try:
            return self._channel_get().get_choices(timeout=_TIMEOUT)
        except slac_devices._channel.ChannelError as e:
            raise DeviceError(f"unable to get choices error={e} {self}") from e

    def destroy(self):
        """Stop all monitoring and disconnect from accessor"""
        with self._lock:
            if self._destroyed:
                return
            self._destroyed = True
            self._callback = None
            c = self._channel
            self._channel = None
        if c is not None:
            c.destroy()

    def get(self):
        """Read from control system

        Returns:
            object: the value from the accessor converted to a Python type; an
            enum's index, not its choice string
        """
        c = self._channel_get()
        s = self._image_shape_get()
        try:
            v = c.get(timeout=_TIMEOUT, enum_index=True)
        except slac_devices._channel.ChannelError as e:
            raise DeviceError(f"unable to get error={e} {self}") from e
        return self._fixup_read(v, s)

    def monitor(self, callback):
        """Monitor accessor and call callback with updates and connection changes

        `get` and `put` may be called while monitoring.

        The argument to the callback is a `PKDict` with ``accessor`` and one or more of:
            error : str
                error occured in the values from the callback (unlikely)
            value : object
                control system reported this change, as `get` would return it
            connected : bool
                connection state changed: True if connected

        Args:
            callback (callable): accepts a single `PKDict` as ag
        """
        with self._lock:
            self._assert_not_destroyed()
            if self._callback:
                raise AssertionError("may only call monitor once")
            self._callback = callback
        c = self._channel_get()
        # Callbacks can't read other accessors, so read the shape now
        s = self._image_shape_get()
        c.monitor(lambda u: self._on_update(u, s), enum_index=True)

    def monitor_stop(self):
        """Stops monitoring accessor"""
        with self._lock:
            if self._destroyed or not self._callback:
                return
            self._callback = None
            c = self._channel
        if c is not None:
            c.monitor_stop()

    def put(self, value):
        """Set accessor to value, without waiting for the IOC to process it

        Args:
            value (object): Value to write to control system
        """
        c = self._channel_get()
        v = self._fixup_write(value)
        try:
            c.put(v, wait=False)
        except slac_devices._channel.ChannelError as e:
            raise DeviceError(f"put error={e} value={v} {self}") from e

    def __repr__(self):
        return f"<_Accessor {self.device.device_name}.{self.accessor_name} {self.meta.cs_address}>"

    def _assert_not_destroyed(self):
        if self._destroyed:
            raise AssertionError(f"destroyed {self}")

    def _channel_get(self):
        with self._lock:
            self._assert_not_destroyed()
            if self._channel is None:
                self._channel = slac_devices._channel.Channel(self.meta.cs_address)
            return self._channel

    def _fixup_read(self, raw, image_shape):
        if self.meta.py_type == bool:
            return bool(raw)
        if image_shape is not None:
            return raw.reshape(image_shape)
        return raw

    def _fixup_write(self, raw):
        if not self.meta.writable:
            raise AccessorPutError(f"read-only {self}")
        if self.meta.py_type == bool:
            value = bool(raw)
        elif self.meta.py_type == int:
            value = int(raw)
        elif self.meta.py_type == float:
            value = float(raw)
        else:
            raise AccessorPutError(f"unhandled py_type={self.meta.py_type} {self}")
        return value

    def _image_shape_get(self):
        """(rows, columns) of an image accessor from the device, or None for other accessors"""
        if self.accessor_name != "image":
            return None
        if self._image_shape is None:
            # TODO(robnagler) need a better way of dealing with this
            self._image_shape = (self.device.get("n_row"), self.device.get("n_col"))
        return self._image_shape

    def _on_update(self, update, image_shape):
        # Called on the client library's thread: see _channel.Channel._on_value
        if "connected" in update:
            self._run_callback(connected=update.connected)
            return
        if (v := update.get("value")) is None:
            pkdlog("missing 'value' in update={} {}", update, self)
            self._run_callback(error="missing value or None")
            return
        if image_shape is not None and not len(v):
            pkdlog("empty image received {}", self)
            return
        self._run_callback(value=self._fixup_read(v, image_shape))

    def _run_callback(self, **kwargs):
        k = PKDict(accessor=self, **kwargs)
        with self._lock:
            c = self._callback
        if c:
            c(k)
