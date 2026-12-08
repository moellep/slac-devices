"""Test slac_devices.screen with slac-db's DEV_CAMERA and the soft IOC in conftest.py

:copyright: Copyright (c) 2026 The Board of Trustees of the Leland Stanford Junior University, through SLAC National Accelerator Laboratory (subject to receipt of any required approvals from the U.S. Dept. of Energy).  All Rights Reserved.
"""

_NUM_CAPTURE = 5


def test_get_image(ioc, dummy_db):
    from pykern.pkunit import pkeq
    from slac_devices.screen import Screen
    import numpy

    s = Screen("DEV_CAMERA")
    try:
        # old Screen.image shape: (n_col, n_row)
        i = s.get("image").reshape(ioc.camera.n_col, ioc.camera.n_row)
        pkeq(i.tolist(), s.get_image().tolist())
        s.put("orient_x", 1)
        # POSIT: orient_x Negative flips axis 0 (as the old Screen did)
        pkeq(numpy.flip(i, 0).tolist(), s.get_image().tolist())
    finally:
        s.put("orient_x", 0)
        s.destroy()


def test_get_refresh_rate(ioc, dummy_db):
    from pykern.pkunit import pkeq
    from slac_devices.screen import Screen

    s = Screen("DEV_CAMERA")
    try:
        pkeq(ioc.camera.ref_rate_vme, s.get_refresh_rate())
        s.put("sys_type", ioc.camera.sys_type_choices.index("LinuxRT"))
        pkeq(ioc.camera.ref_rate, s.get_refresh_rate())
    finally:
        s.put("sys_type", 0)
        s.destroy()


def test_meta_dump(dummy_db):
    from pykern.pkunit import pkeq
    from slac_devices.screen import Screen

    d = Screen("DEV_CAMERA").meta_dump()
    pkeq("DEV_AREA", d.area)
    pkeq("13SIM1:image1:ArrayData", d.accessor.image)


def test_save_images(ioc, dummy_db):
    _save_and_check(ioc, extra_metadata=None)


def test_save_images_extra_metadata(ioc, dummy_db):
    _save_and_check(
        ioc,
        extra_metadata={
            "Comments": "Emittance Scan for HTR.",
            "QUAD1_BACT": 0.23,
            "area": "user area",
        },
    )


def _save_and_check(ioc, extra_metadata):
    from pykern import pkunit
    from pykern.pkunit import pkeq, pkok
    from slac_devices.screen import Screen
    import h5py
    import numpy
    import time

    s = Screen("DEV_CAMERA")
    k = set(s.meta) - {"accessor"}
    if extra_metadata:
        k.update("user_area" if x == "area" else x for x in extra_metadata)
    s.set_hdf_save_location(str(pkunit.empty_work_dir()))
    s.put("acquire", 1)
    try:
        for is_threaded in (True, False):
            s.save_images(
                num_to_capture=_NUM_CAPTURE,
                threaded=is_threaded,
                extra_metadata=extra_metadata,
            )
            while s.is_saving_images:
                time.sleep(0.1)
            with h5py.File(s.last_save_filepath, "r") as f:
                pkeq(_NUM_CAPTURE, len(f))
                v = []
                for d in f.values():
                    pkeq(k, set(d.attrs.keys()))
                    pkeq((ioc.camera.n_col, ioc.camera.n_row), d.shape)
                    # each frame is one value; see conftest.py
                    pkeq(1, len(numpy.unique(d[()])))
                    v.append(int(d[0, 0]))
                pkok(len(set(v)) == _NUM_CAPTURE, "repeated frames={}", v)
    finally:
        s.put("acquire", 0)
        s.destroy()
