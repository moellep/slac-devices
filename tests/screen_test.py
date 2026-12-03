_IMAGE_SHAPE = (20, 30)
_NUM_CAPTURE = 100


def test_hdf5_saving():
    _save_and_check(extra_metadata=None)


def test_hdf5_with_user_metadata():
    from datetime import datetime

    _save_and_check(
        extra_metadata={
            "Comments": "Emittance Scan for HTR.",
            "QUAD1_BACT": 0.23,
            "QUAD_1_UNITS": "kG",
            "timestamp": str(datetime.now()),
        },
    )


def test_serialization():
    from pykern.pkunit import pkeq
    from slac_devices.screen import Screen

    s = _screen()
    i = s.model_dump()
    pkeq(
        s.controls_information.PVs.image.pvname,
        i["controls_information"]["PVs"]["image"],
    )
    # create screen from info dict
    pkeq(s, Screen(**i))


def _save_and_check(extra_metadata):
    from datetime import datetime, timedelta
    from pykern import pkunit
    from pykern.pkunit import pkeq, pkok
    from unittest.mock import PropertyMock, patch
    import h5py
    import numpy
    import os
    import time

    s = _screen()
    s.hdf_save_location = str(pkunit.empty_work_dir())
    k = set(s.metadata.model_dump().keys())
    if extra_metadata:
        k.update(extra_metadata.keys())
    t0 = datetime.now()
    with (
        patch(
            "slac_devices.screen.Screen.image", new_callable=PropertyMock
        ) as mock_image,
        patch(
            "slac_devices.screen.Screen.image_timestamp", new_callable=PropertyMock
        ) as mock_timestamp,
    ):
        mock_image.return_value = numpy.zeros(shape=_IMAGE_SHAPE)
        # return an incrementing timestamp each time .image_timestamp is accessed
        mock_timestamp.side_effect = [
            t0 + timedelta(seconds=i) for i in range(_NUM_CAPTURE * 10)
        ]
        for is_threaded in (True, False):
            s.save_images(
                num_to_capture=_NUM_CAPTURE,
                threaded=is_threaded,
                extra_metadata=extra_metadata,
            )
            while s.is_saving_images:
                time.sleep(1)
            p = s.last_save_filepath
            pkok(os.path.exists(p), "expected file to exist: {}", p)
            with h5py.File(p, "r") as f:
                pkeq(_NUM_CAPTURE, len(f))
                for d in f:
                    # metadata is stored as attributes in HDF5
                    pkeq(k, set(f[d].attrs.keys()))
                    pkok(
                        numpy.array_equal(numpy.zeros(shape=_IMAGE_SHAPE), f[d]),
                        "unexpected image data in dataset={}",
                        d,
                    )


def _screen():
    from slac_devices.reader import create_screen

    return create_screen("BC1").screens["OTR11"]
