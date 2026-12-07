from unittest import TestCase
from unittest.mock import MagicMock, patch

from pykern.pkcollections import PKDict

from slac_devices.toroid import Toroid, ToroidCollection


class ToroidTest(TestCase):
    """Toroid with slac-db replaced by a dict"""

    def setUp(self) -> None:
        p = patch("slac_db.device.build_device", new_callable=MagicMock)
        self.addCleanup(p.stop)
        p.start().return_value = PKDict(
            area="DL1",
            cs_name="TORO:IN20:431",
            accessor=PKDict(
                tmit=PKDict(
                    accessor_name="tmit",
                    cs_address="TORO:IN20:431:TMIT",
                    py_type=float,
                ),
            ),
        )

    def test_collection(self) -> None:
        t = Toroid("IM02")
        c = ToroidCollection(toroids={"IM02": t, "IM03": {}})
        self.assertIs(c.toroids["IM02"], t)
        self.assertEqual(c.toroids["IM03"].device_name, "IM03")

    def test_meta(self) -> None:
        t = Toroid("IM02")
        self.assertEqual(t.meta.area, "DL1")
        self.assertEqual(t.accessor("tmit").channel_address, "ca://TORO:IN20:431:TMIT")

    def test_scan_buffer(self) -> None:
        b = MagicMock()
        Toroid("IM02").scan_buffer(b, pad=True)
        b.get.assert_called_once_with("TORO:IN20:431:TMIT", pad=True)
