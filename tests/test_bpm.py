from unittest import TestCase
from unittest.mock import MagicMock, patch

from pykern.pkcollections import PKDict

from slac_devices.bpm import BPM, BPMCollection
from slac_devices.element import DeviceError


class BPMTest(TestCase):
    """BPM with slac-db replaced by a dict"""

    def setUp(self) -> None:
        p = patch("slac_db.device.build_device", new_callable=MagicMock)
        self.addCleanup(p.stop)
        p.start().side_effect = lambda n: PKDict(
            area="DIAG0",
            cs_name="BPMS:DIAG0:190",
            sum_l_meters=46.2,
            accessor=(
                PKDict()
                if n == "BPMBP10"
                else PKDict(
                    {
                        a: PKDict(
                            accessor_name=a,
                            cs_address="BPMS:DIAG0:190:" + a.upper(),
                            py_type=float,
                        )
                        for a in ("tmit", "x", "y")
                    }
                )
            ),
        )

    def test_buffer_data(self) -> None:
        b = MagicMock()
        BPM("BPMDG001").buffer_data(b, "tmit", pad=True)
        b.get.assert_called_once_with("BPMS:DIAG0:190:TMIT", pad=True)

    def test_collection(self) -> None:
        d = BPM("BPMDG001")
        c = BPMCollection(bpms={"BPMDG001": d, "BPMDG002": {}, "BPMBP10": {}})
        self.assertIs(c.bpms["BPMDG001"], d)
        self.assertEqual(list(c.bpms), ["BPMDG001", "BPMDG002"])

    def test_meta(self) -> None:
        d = BPM("BPMDG001")
        self.assertEqual(d.meta.sum_l_meters, 46.2)
        self.assertEqual(d.accessor("x").channel_address, "ca://BPMS:DIAG0:190:X")

    def test_missing_accessors(self) -> None:
        with self.assertRaisesRegex(DeviceError, "BPMBP10"):
            BPM("BPMBP10")

    def test_scan_buffer(self) -> None:
        b = MagicMock()
        b.get.side_effect = lambda a, **k: a
        self.assertEqual(
            BPM("BPMDG001").scan_buffer(b, pad=True),
            {"x": "BPMS:DIAG0:190:X", "y": "BPMS:DIAG0:190:Y"},
        )
