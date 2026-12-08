from slac_devices.reader import (
    create_area,
    create_device,
    create_many_devices,
)
from slac_devices.magnet import Magnet
from slac_devices.area import Area
from slac_devices.element import DeviceError
import unittest
from unittest.mock import patch, MagicMock
import os


class TestAreaReader(unittest.TestCase):
    def _patch_bpms(self):
        """slac-db with BPM GOOD (tmit, x, y) and BAD (no accessors)"""
        from pykern.pkcollections import PKDict

        def _build_device(name):
            return PKDict(
                area="DIAG0",
                cs_name="BPMS:DIAG0:" + name,
                accessor=PKDict(
                    {
                        a: PKDict(
                            accessor_name=a,
                            cs_address=f"BPMS:DIAG0:{name}:{a.upper()}",
                            py_type=float,
                        )
                        for a in (("tmit", "x", "y") if name == "GOOD" else ())
                    }
                ),
            )

        p = patch("slac_db.device.build_device", side_effect=_build_device)
        self.addCleanup(p.stop)
        p.start()

    def test_create_area_keeps_valid_devices_when_one_is_invalid(self):
        self._patch_bpms()
        with patch("slac_devices.reader.slac_db.get_device") as mock_get_device:
            mock_get_device.return_value = {"bpms": {"GOOD": {}, "BAD": {}}}
            result = create_area(area="DIAG0")

        self.assertIsInstance(result, Area)
        self.assertIn("GOOD", result.bpms)
        self.assertNotIn("BAD", result.bpms)

    def test_create_area_returns_area_when_all_devices_invalid(self):
        self._patch_bpms()
        with patch("slac_devices.reader.slac_db.get_device") as mock_get_device:
            mock_get_device.return_value = {"bpms": {"BAD": {}}}
            result = create_area(area="DIAG0")

        self.assertIsInstance(result, Area)
        self.assertIsNone(result.bpms)

    def test_create_area_supports_tcavs(self):
        from pykern.pkcollections import PKDict

        with patch(
            "slac_db.device.build_device",
            return_value=PKDict(area="DL1", cs_name="TCAV:IN20:490", accessor=PKDict()),
        ), patch("slac_devices.reader.slac_db.get_device") as mock_get_device:
            mock_get_device.return_value = {"tcavs": {"TCAV0": {}}}
            result = create_area(area="DL1")

        self.assertIsInstance(result, Area)
        self.assertEqual(result.tcavs["TCAV0"].device_name, "TCAV0")


class TestCreateManyDevices(unittest.TestCase):
    def test_creates_devices_of_mixed_types_in_input_order(self):
        from slac_devices.bpm import BPM
        from slac_devices.lblm import LBLM

        result = create_many_devices(["LBLM01A", "SOL1B", "BPMDG001"])
        self.assertEqual(list(result), ["LBLM01A", "SOL1B", "BPMDG001"])
        self.assertIsInstance(result["LBLM01A"], LBLM)
        self.assertIsInstance(result["SOL1B"], Magnet)
        self.assertIsInstance(result["BPMDG001"], BPM)

    def test_unknown_name_raises(self):
        with self.assertRaises(DeviceError):
            create_many_devices(["SOL1B", "BAD-DEVICE-NAME"])

    def test_unusable_device_raises(self):
        # PMT755 has no qdcraw PV in slac_db.
        with self.assertRaises(DeviceError):
            create_many_devices(["PMT755", "SOL1B"])

    def test_duplicates_created_once(self):
        with patch(
            "slac_devices.reader.create_device", wraps=create_device
        ) as mock_create:
            result = create_many_devices(["SOL1B", "SOL1B"])
        self.assertEqual(list(result), ["SOL1B"])
        mock_create.assert_called_once_with("SOL1B")

    def test_empty_input_returns_empty_dict(self):
        self.assertEqual(create_many_devices([]), {})


class TestCreateDevice(unittest.TestCase):
    def test_unknown_name_raises(self):
        with self.assertRaisesRegex(DeviceError, "BAD-DEVICE-NAME"):
            create_device("BAD-DEVICE-NAME")
