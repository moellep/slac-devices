from unittest import TestCase
from unittest.mock import MagicMock, patch

from pykern.pkcollections import PKDict

from slac_devices.wire import RangeStatus, SpeedState, Wire

_VALUES = PKDict(
    beam_rate=120.0,
    mps_speed=0.1,
    scan_pulses=240,
    speed_max=1200.0,
    speed_min=50.0,
    u_speed_calc=0.0,
    u_wire_inner=0.0,
    u_wire_outer=0.0,
    use_u_wire=0,
    use_x_wire=1,
    use_y_wire=1,
    x_speed_calc=500.0,
    x_wire_inner=0.0,
    x_wire_outer=1000.0,
    y_speed_calc=1500.0,
    y_wire_inner=0.0,
    y_wire_outer=3000.0,
)


class WireTest(TestCase):
    """Wire's methods, with slac-db and the control system replaced by dicts"""

    def setUp(self) -> None:
        self.values = PKDict(_VALUES)
        p = patch("slac_db.device.build_device", new_callable=MagicMock)
        self.addCleanup(p.stop)
        p.start().return_value = PKDict(
            area="BYP",
            cs_name="WSBP2",
            accessor=PKDict(
                {
                    k: PKDict(accessor_name=k, cs_address="WSBP2:" + k, py_type=float)
                    for k in self.values
                }
            ),
        )
        self.wire = Wire("WSBP2")
        for n, f in (
            ("get", lambda s, a: self.values[a]),
            ("put", lambda s, a, v: self.values.__setitem__(a, v)),
        ):
            p = patch.object(Wire, n, f)
            self.addCleanup(p.stop)
            p.start()

    def test_commands(self) -> None:
        for m in ("abort_scan", "initialize", "retract", "start_scan"):
            getattr(self.wire, m)()
            self.assertEqual(self.values[m], 1)

    def test_get_active_profiles(self) -> None:
        self.assertEqual(self.wire.get_active_profiles(), ["x", "y"])

    def test_get_invalid_profiles(self) -> None:
        i = self.wire.get_invalid_profiles()
        self.assertEqual([s.profile for s in i], ["y"])
        self.assertEqual(i[0].state, SpeedState.TOO_FAST)

    def test_get_range(self) -> None:
        self.assertEqual(self.wire.get_range("X"), [0.0, 1000.0])
        with self.assertRaises(ValueError):
            self.wire.get_range("z")

    def test_get_range_status(self) -> None:
        s = self.wire.get_range_status("x")
        self.assertEqual(s.state, SpeedState.OK)
        self.assertEqual(s.speed_floor, 100.0)
        self.assertEqual(s.scan_pulses, 240)

    def test_meta(self) -> None:
        self.assertEqual(self.wire.device_name, "WSBP2")
        self.assertEqual(self.wire.meta.area, "BYP")
        self.assertEqual(
            self.wire.accessor("x_wire_inner").channel_address,
            "ca://WSBP2:x_wire_inner",
        )

    def test_position_buffer(self) -> None:
        b = MagicMock()
        self.wire.position_buffer(b, pad=True)
        b.get.assert_called_once_with("WSBP2:POSN", pad=True)

    def test_set_range(self) -> None:
        self.wire.set_range("u", 100, 900)
        self.assertEqual(self.wire.get_range("u"), [100, 900])
        with self.assertRaises(ValueError):
            self.wire.set_range("u", 900, 100)

    def test_set_use(self) -> None:
        self.wire.set_use("u", True)
        self.assertEqual(self.wire.get_active_profiles(), ["x", "y", "u"])
        with self.assertRaises(ValueError):
            self.wire.set_use("u", 1)

    def test_speeds_um(self) -> None:
        self.assertEqual(self.wire.get_mps_speed_um(), 100.0)
        self.assertEqual(self.wire.get_speed_floor_um(), 100.0)
        self.values.mps_speed = 0.02
        self.assertEqual(self.wire.get_speed_floor_um(), 50.0)


class RangeStatusTest(TestCase):
    def setUp(self) -> None:
        self.values = {
            "profile": "x",
            "inner": 0,
            "outer": 1000,
            "speed": 500.0,
            "beam_rate": 120.0,
            "speed_floor": 100.0,
            "speed_max": 1200.0,
            "scan_pulses": 240,
        }

    def _status(self, **overrides) -> RangeStatus:
        return RangeStatus.from_values(**{**self.values, **overrides})

    def test_ok(self):
        status = self._status()
        self.assertEqual(status.state, SpeedState.OK)
        self.assertTrue(status.valid)

    def test_too_fast(self):
        status = self._status(speed=1500.0)
        self.assertEqual(status.state, SpeedState.TOO_FAST)
        # width 1000 * 1200 / 1500 = 800
        self.assertEqual(status.max_width, 800)

    def test_too_slow(self):
        status = self._status(speed=50.0)
        self.assertEqual(status.state, SpeedState.TOO_SLOW)
        # width 1000 * 100 / 50 = 2000
        self.assertEqual(status.min_width, 2000)

    def test_limits_are_exclusive(self):
        self.assertEqual(self._status(speed=1200.0).state, SpeedState.TOO_FAST)
        self.assertEqual(self._status(speed=100.0).state, SpeedState.TOO_SLOW)

    def test_no_beam(self):
        status = self._status(beam_rate=0)
        self.assertEqual(status.state, SpeedState.NO_BEAM)
        self.assertFalse(status.valid)

    def test_bad_range(self):
        status = self._status(inner=1000, outer=1000)
        self.assertEqual(status.state, SpeedState.BAD_RANGE)
        self.assertFalse(status.valid)

    def test_numpy_values_are_accepted(self):
        import numpy as np

        status = self._status(speed=np.float64(500.0), scan_pulses=np.int64(240))
        self.assertEqual(status.scan_pulses, 240)
