from unittest import TestCase
from unittest.mock import MagicMock, patch

from pykern.pkcollections import PKDict

from slac_devices.tcav import TCAV, TCAVCollection


class TCAVTest(TestCase):
    """TCAV with slac-db replaced by a dict"""

    def setUp(self) -> None:
        p = patch("slac_db.device.build_device", new_callable=MagicMock)
        self.addCleanup(p.stop)
        p.start().return_value = PKDict(
            area="DL1",
            cs_name="TCAV:IN20:490",
            l_eff=0.668024,
            rf_freq=2856.0,
            accessor=PKDict(
                phase_des_beamcode1=PKDict(
                    accessor_name="phase_des_beamcode1",
                    cs_address="TCAV:IN20:490:TC0_PDES_DS0",
                    py_type=float,
                ),
            ),
        )

    def test_collection(self) -> None:
        t = TCAV("TCAV0")
        c = TCAVCollection(tcavs={"TCAV0": t, "TCAV3": {}})
        self.assertIs(c.tcavs["TCAV0"], t)
        self.assertEqual(c.tcavs["TCAV3"].device_name, "TCAV3")

    def test_meta(self) -> None:
        t = TCAV("TCAV0")
        self.assertEqual(t.meta.rf_freq, 2856.0)
        self.assertEqual(
            t.accessor("phase_des_beamcode1").channel_address,
            "ca://TCAV:IN20:490:TC0_PDES_DS0",
        )
