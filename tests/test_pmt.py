from unittest import TestCase
from unittest.mock import MagicMock, patch

from pykern.pkcollections import PKDict

from slac_devices.element import DeviceError
from slac_devices.pmt import PMT, PMTCollection


class PMTTest(TestCase):
    """PMT with slac-db replaced by a dict"""

    def setUp(self) -> None:
        p = patch("slac_db.device.build_device", new_callable=MagicMock)
        self.addCleanup(p.stop)
        self.build_device = p.start()
        self.build_device.side_effect = lambda n: PKDict(
            area="LTUH",
            cs_name="PMT:LTUH:756",
            accessor=(
                PKDict()
                if n == "PMT755"
                else PKDict(
                    qdcraw=PKDict(
                        accessor_name="qdcraw",
                        cs_address="PMT:LTUH:756:QDCRAW",
                        py_type=float,
                    ),
                )
            ),
        )

    def test_collection(self) -> None:
        p = PMT("PMT756")
        c = PMTCollection(pmts={"PMT756": p, "PMT820": {}, "PMT755": {}})
        self.assertIs(c.pmts["PMT756"], p)
        self.assertEqual(list(c.pmts), ["PMT756", "PMT820"])

    def test_meta(self) -> None:
        p = PMT("PMT756")
        self.assertEqual(p.meta.area, "LTUH")
        self.assertEqual(
            p.accessor("qdcraw").channel_address, "ca://PMT:LTUH:756:QDCRAW"
        )

    def test_no_qdcraw(self) -> None:
        with self.assertRaises(DeviceError):
            PMT("PMT755")

    def test_scan_buffer(self) -> None:
        b = MagicMock()
        PMT("PMT756").scan_buffer(b, pad=True)
        b.get.assert_called_once_with("PMT:LTUH:756:QDCRAW", pad=True)
