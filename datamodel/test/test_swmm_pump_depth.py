import os
import unittest
from decimal import Decimal

import psycopg

from .utils import DEFAULT_PG_SERVICE, DbTestBase


class TestSwmmPumpDepth(unittest.TestCase, DbTestBase):
    @classmethod
    def setUpClass(cls):
        pgservice = os.environ.get("PGSERVICE") or DEFAULT_PG_SERVICE
        cls.conn = psycopg.connect(f"service={pgservice}")

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        cls.conn.close()

    def make_node(self, identifier, x, bottom_level):
        status = self.execute(
            "SELECT code FROM tww_vl.wastewater_structure_status WHERE vsacode=8493"
        )
        structure = self.insert(
            "vw_tww_wastewater_structure",
            {
                "identifier": identifier,
                "ws_type": "manhole",
                "status": status,
                "situation3d_geometry": self.make_point_2d(x, 1200000),
                "wn_bottom_level": bottom_level,
            },
        )
        return self.select("vw_tww_wastewater_structure", structure)["wn_obj_id"]

    def make_pump(self, inlet, outlet, start, stop, warning=None):
        pump = self.insert(
            "vw_pump",
            {
                "identifier": "SWMM pump",
                "fk_wastewater_node": inlet,
                "fk_overflow_to": outlet,
                "start_level": start,
                "stop_level": stop,
            },
        )
        row = self.select("swmm_vw_pumps", pump, attrname="name")
        self.assertIsNotNone(row)
        self.assertEqual(row["fromnode"], inlet)
        self.assertEqual(row["tonode"], outlet)
        if warning is None:
            self.assertIsNone(row["message"])
        else:
            self.assertIn(pump, row["message"])
            self.assertIn(warning, row["message"])
        return row["startupdepth"], row["shutoffdepth"]

    def test_thresholds_are_relative_to_inlet(self):
        inlet = self.make_node("Pump inlet", 2600000, 410)
        outlet = self.make_node("Pump outlet", 2600010, 409)
        junction = self.select("swmm_vw_junctions", inlet, attrname="name")
        self.assertEqual(junction["invertelev"], Decimal("410"))
        self.assertEqual(
            self.make_pump(inlet, outlet, Decimal("412.5"), Decimal("411")),
            (Decimal("2.5"), Decimal("1")),
        )

    def test_null_thresholds_are_preserved(self):
        inlet = self.make_node("Null pump inlet", 2600020, 410)
        outlet = self.make_node("Null pump outlet", 2600030, 409)
        self.assertEqual(self.make_pump(inlet, outlet, None, None), (None, None))

    def test_missing_invert_matches_junction_default(self):
        inlet = self.make_node("Unknown invert", 2600040, None)
        outlet = self.make_node("Default pump outlet", 2600050, 409)
        junction = self.select("swmm_vw_junctions", inlet, attrname="name")
        self.assertEqual(junction["invertelev"], Decimal("0"))
        self.assertEqual(
            self.make_pump(inlet, outlet, Decimal("2.5"), Decimal("1")),
            (Decimal("2.5"), Decimal("1")),
        )

    def test_below_invert_thresholds_are_not_clamped(self):
        inlet = self.make_node("Below invert inlet", 2600060, 410)
        outlet = self.make_node("Below invert outlet", 2600070, 409)
        self.assertEqual(
            self.make_pump(
                inlet, outlet, Decimal("409"), Decimal("408"), "below the inlet invert"
            ),
            (Decimal("-1"), Decimal("-2")),
        )

    def test_threshold_at_invert_warns_about_disabled_control(self):
        inlet = self.make_node("Zero depth inlet", 2600080, 410)
        outlet = self.make_node("Zero depth outlet", 2600090, 409)
        self.assertEqual(
            self.make_pump(inlet, outlet, Decimal("412"), Decimal("410"), "disabled threshold"),
            (Decimal("2"), Decimal("0")),
        )
