import os
import unittest
from decimal import Decimal

import psycopg

from .utils import DEFAULT_PG_SERVICE, DbTestBase


class TestSwmmSubareasState(unittest.TestCase, DbTestBase):
    @classmethod
    def setUpClass(cls):
        pgservice = os.environ.get("PGSERVICE") or DEFAULT_PG_SERVICE
        cls.conn = psycopg.connect(f"service={pgservice}")

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        cls.conn.close()

    def make_node(self, identifier, x):
        structure = self.insert(
            "vw_tww_wastewater_structure",
            {
                "identifier": identifier,
                "ws_type": "manhole",
                "situation3d_geometry": self.make_point_2d(x, 1200000),
            },
        )
        return self.select("vw_tww_wastewater_structure", structure)["wn_obj_id"]

    def make_catchment(self):
        wastewater = self.make_node("Wastewater outlet", 2600100)
        rainwater = self.make_node("Rainwater outlet", 2600110)
        return self.insert(
            "catchment_area",
            {
                "surface_area": 5,
                "fk_wastewater_networkelement_ww_current": wastewater,
                "fk_wastewater_networkelement_ww_planned": wastewater,
                "fk_wastewater_networkelement_rw_current": rainwater,
                "fk_wastewater_networkelement_rw_planned": rainwater,
            },
            schema="tww_od",
        )

    def test_subareas_use_same_states_as_subcatchments(self):
        catchment = self.make_catchment()
        prefix = catchment.replace(" ", "_")
        expected = {
            (f"{prefix}_{kind}_{state}", state)
            for kind in ("rw", "ww")
            for state in ("current", "planned")
        }
        cur = self.cursor()
        cur.execute(
            "SELECT name, state FROM tww_app.swmm_vw_subcatchments WHERE tag=%s",
            (catchment,),
        )
        self.assertCountEqual(cur.fetchall(), expected)
        cur.execute(
            "SELECT subcatchment, state FROM tww_app.swmm_vw_subareas WHERE tag=%s",
            (catchment,),
        )
        self.assertCountEqual(cur.fetchall(), expected)

    def test_names_and_default_parameters_are_preserved(self):
        catchment = self.make_catchment()
        prefix = catchment.replace(" ", "_")
        cur = self.cursor()
        cur.execute(
            """
            SELECT subcatchment, nimperv, nperv, simperv, sperv, pctzero, routeto
            FROM tww_app.swmm_vw_subareas WHERE tag=%s
            """,
            (catchment,),
        )
        defaults = (
            Decimal("0.01"),
            Decimal("0.1"),
            Decimal("0.05"),
            Decimal("0.05"),
            25,
            "OUTLET",
        )
        self.assertCountEqual(
            cur.fetchall(),
            [
                (f"{prefix}_{kind}_{state}", *defaults)
                for kind in ("rw", "ww")
                for state in ("current", "planned")
            ],
        )

    def test_unconnected_catchment_is_not_exported(self):
        catchment = self.insert(
            "catchment_area", {"surface_area": 5}, schema="tww_od"
        )
        self.assertEqual(
            self.execute(
                "SELECT count(*) FROM tww_app.swmm_vw_subareas WHERE tag=%s",
                (catchment,),
            ),
            0,
        )
