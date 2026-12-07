from unittest import TestCase
from unittest.mock import MagicMock, patch

from pykern.pkcollections import PKDict

from slac_devices.lblm import LBLM, LBLMCollection


class LBLMTest(TestCase):
    """LBLM with slac-db replaced by a dict"""

    def setUp(self) -> None:
        p = patch("slac_db.device.build_device", new_callable=MagicMock)
        self.addCleanup(p.stop)
        p.start().return_value = PKDict(
            area="LTUH",
            cs_name="LBLM:LTUH:433:A",
            accessor=PKDict(
                gain=PKDict(
                    accessor_name="gain",
                    cs_address="LBLM:LTUH:433:A:FAST_AMP_GAIN",
                    py_type=float,
                ),
            ),
        )

    def test_collection(self) -> None:
        d = LBLM("LBLM30A")
        c = LBLMCollection(lblms={"LBLM30A": d, "LBLM30B": {}})
        self.assertIs(c.lblms["LBLM30A"], d)
        self.assertEqual(c.lblms["LBLM30B"].device_name, "LBLM30B")

    def test_meta(self) -> None:
        d = LBLM("LBLM30A")
        self.assertEqual(d.meta.area, "LTUH")
        self.assertEqual(
            d.accessor("gain").channel_address, "ca://LBLM:LTUH:433:A:FAST_AMP_GAIN"
        )

    def test_scan_buffer(self) -> None:
        b = MagicMock()
        LBLM("LBLM30A").scan_buffer(b, pad=True)
        b.get.assert_called_once_with("LBLM:LTUH:433:A:FAST", pad=True)
