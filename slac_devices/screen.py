"""Profile monitor screens (cameras), looked up by name in slac-db

Read and write plain values with ``screen.get(name)`` /
``screen.put(name, value)``, e.g. ``get("resolution")`` (um per pixel),
``get("target_status")``; an enum's choices are
``screen.accessor(name).choices``.

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

from pydantic import field_validator
from pykern.pkcollections import PKDict
from pykern.pkdebug import pkdc, pkdlog, pkdp
from typing import Dict
import datetime
import h5py
import numpy
import os
import queue
import slac_devices
import slac_devices.element
import threading


class Screen(slac_devices.element.Device):
    """Screen

    Attributes:
        device_name (str): MAD name, e.g. ``OTR2``
        hdf_save_location (str): directory for `save_images` files
        is_saving_images (bool): True while `save_images` runs
        last_save_filepath (str): file written by the last `save_images`
        meta (PKDict): slac-db metadata and accessors
    """

    REQUIRED_ACCESSORS = ("image", "n_col", "n_row", "resolution")

    def __init__(self, device_name):
        super().__init__(device_name)
        self.hdf_save_location = "."
        self.is_saving_images = False
        self.last_save_filepath = ""

    def get_image(self):
        """Current image, flipped to the screen's orientation

        Returns:
            numpy.ndarray: shape ``(n_col, n_row)``, as the old ``Screen.image``
        """
        return self._image(self.get("image"), self._orientation())

    def get_refresh_rate(self):
        """Camera frame rate, from the accessor for its system type

        Returns:
            int: frames per second
        """
        t = self._choice("sys_type")
        if t == "VME":
            return self.get("ref_rate_vme")
        if t == "LinuxRT":
            return self.get("ref_rate")
        raise ValueError(f"unknown sys_type={t} {self}")

    def save_images(
        self,
        num_to_capture=1,
        extra_metadata=None,
        threaded=True,
        timeout_in_seconds=10,
    ):
        """Capture new images and write them to an HDF5 file

        The file is ``<hdf_save_location>/<timestamp>_<device_name>.h5``,
        one dataset per image, with the screen's metadata and
        ``extra_metadata`` as attributes of each.

        Args:
            num_to_capture (int): images to capture [1]
            extra_metadata (dict): more attributes; a key that is also a
                metadata key is written as ``user_<key>`` [None]
            threaded (bool): capture in a thread so GUIs don't block [True]
            timeout_in_seconds (float): stop, and save what was captured,
                if no new image arrives within this time [10]
        """
        self.is_saving_images = True
        a = (num_to_capture, extra_metadata, timeout_in_seconds)
        if threaded:
            # not joined: joining blocked the pyqt main thread
            threading.Thread(target=self._take_images, args=a).start()
        else:
            self._take_images(*a)

    def set_hdf_save_location(self, path):
        """Set the directory for `save_images` files

        Args:
            path (str): existing directory
        """
        if not os.path.isdir(path):
            raise ValueError(f"not a directory path={path} {self}")
        self.hdf_save_location = path

    def __repr__(self):
        return f"<Screen {self.device_name}>"

    def _choice(self, accessor_name):
        """Value of an enum or string accessor as a string"""
        v = self.get(accessor_name)
        return v if isinstance(v, str) else self.accessor(accessor_name).choices[v]

    def _hdf5_path(self):
        s = datetime.datetime.now().isoformat()
        for c in ".-:":
            s = s.replace(c, "_")
        return os.path.join(self.hdf_save_location, f"{s}_{self.device_name}.h5")

    def _image(self, image, orientation):
        """``image`` in the old ``Screen.image`` shape, flipped by ``orientation``"""
        # POSIT: element reshapes to (n_row, n_col); old Screen.image
        # reshaped to (n_col, n_row), which slac-measurements expects
        rv = image.reshape(image.shape[::-1])
        # POSIT: same axes as the old Screen.flip_image (orient_x flips axis 0)
        for i, n in enumerate(("orient_x", "orient_y")):
            if orientation[n] == "Negative":
                rv = numpy.flip(rv, i)
        return rv

    def _monitor_images(self, num_collect, timeout):
        """New images from a monitor; fewer on timeout or error"""
        o = self._orientation()
        q = queue.Queue()
        a = self.accessor("image")
        rv = []
        # POSIT: a monitor's first value is the current image, not a new one
        skip = True
        a.monitor(q.put)
        try:
            while len(rv) < num_collect:
                try:
                    u = q.get(timeout=timeout)
                except queue.Empty:
                    pkdlog(
                        "timeout after {} of {} images {}", len(rv), num_collect, self
                    )
                    break
                if "error" in u:
                    pkdlog("error={} after {} images {}", u.error, len(rv), self)
                    break
                if "value" not in u:
                    continue
                if skip:
                    skip = False
                    continue
                rv.append(self._image(u.value, o))
        finally:
            a.monitor_stop()
        return rv

    def _orientation(self):
        return PKDict(
            {
                n: self._choice(n) if self.has_accessor(n) else None
                for n in ("orient_x", "orient_y")
            }
        )

    def _take_images(self, num_collect, extra_metadata, timeout):
        """Collect images from a monitor, then write them all to HDF5"""
        try:
            p = self._hdf5_path()
            self._write_hdf5(
                self._monitor_images(num_collect, timeout), p, extra_metadata
            )
            self.last_save_filepath = p
        finally:
            self.is_saving_images = False

    def _write_hdf5(self, images, path, extra_metadata):
        m = PKDict({k: v for k, v in self.meta.items() if k != "accessor"})
        x = PKDict(
            {
                ("user_" + k if k in m else k): v
                for k, v in (extra_metadata or {}).items()
            }
        )
        with h5py.File(path, "a") as f:
            for i, image in enumerate(images):
                # TODO: are images always unsigned shorts?
                d = f.create_dataset(name=str(i), data=image, dtype=numpy.ushort)
                for k, v in (m | x).items():
                    d.attrs[k] = h5py.Empty("f4") if v is None else v


class ScreenCollection(slac_devices.BaseModel):
    screens: Dict[str, Screen]

    def set_hdf_save_location(self, path):
        """Set the directory for `Screen.save_images` files of every screen

        Args:
            path (str): existing directory
        """
        for s in self.screens.values():
            s.set_hdf_save_location(path)

    @field_validator("screens", mode="before")
    def validate_screens(cls, v):
        rv = {}
        for n, s in v.items():
            if not isinstance(s, Screen):
                try:
                    s = Screen(n)
                except slac_devices.element.DeviceError as e:
                    pkdlog("skipping screen={} error={}", n, e)
                    continue
            rv[n] = s
        return rv
