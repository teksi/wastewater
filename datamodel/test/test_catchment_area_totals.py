import os
import unittest

import psycopg

from .utils import DEFAULT_PG_SERVICE, DbTestBase


class TestCatchmentAreaTotals(unittest.TestCase, DbTestBase):
    @classmethod
    def setUpClass(cls):
        pgservice = os.environ.get("PGSERVICE") or DEFAULT_PG_SERVICE
        cls.conn = psycopg.connect(f"service={pgservice}")

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        cls.conn.close()

    def make_log_card(self, identifier, x, **fields):
        structure = self.insert(
            "vw_tww_wastewater_structure",
            {
                "identifier": identifier,
                "ws_type": "special_structure",
                "situation3d_geometry": self.make_point_2d(x, 1200000),
            },
        )
        node = self.select("vw_tww_wastewater_structure", structure)["wn_obj_id"]
        card = self.insert(
            "log_card", {"fk_pwwf_wastewater_node": node, **fields}, schema="tww_od"
        )
        return card, node

    def make_totals(self, node):
        hydraulic_data = self.insert(
            "hydraulic_char_data",
            {"fk_wastewater_node": node, "status": 6372},
            schema="tww_od",
        )
        return self.insert(
            "catchment_area_totals",
            {"fk_hydraulic_char_data": hydraulic_data},
            schema="tww_od",
        )

    def assert_totals(self, obj_id, expected):
        self.cursor().execute(
            "REFRESH MATERIALIZED VIEW tww_app.vw_catchment_area_totals_aggregated"
        )
        row = self.select("vw_catchment_area_totals_aggregated", obj_id)
        self.assertIsNotNone(row)
        for field, value in expected.items():
            self.assertEqual(row[field], value, field)

    def test_direct_catchment_without_main_structure(self):
        card, node = self.make_log_card("Standalone card", 2600000)
        totals = self.make_totals(node)
        self.insert(
            "catchment_area",
            {
                "surface_area": 10,
                "fk_special_building_ww_current": card,
                "population_density_current": 20,
                "seal_factor_ww_current": 30,
                "discharge_coefficient_ww_current": 40,
                "waste_water_production_current": 3,
            },
            schema="tww_od",
        )
        self.assert_totals(
            totals,
            {
                "surface_area": 10,
                "surface_imp": 3,
                "surface_red": 4,
                "population": 200,
                "waste_water_production": 3,
            },
        )

    def test_direct_areas_are_not_multiplied_by_upstream_cards(self):
        card, node = self.make_log_card("Main card", 2600100)
        subordinate, _ = self.make_log_card(
            "Subordinate card", 2600200, fk_main_structure=card
        )
        upstream, _ = self.make_log_card("Upstream card", 2600300)
        tributary, _ = self.make_log_card("Tributary card", 2600400)
        totals = self.make_totals(node)

        self.insert(
            "catchment_area",
            {
                "surface_area": 10,
                "fk_special_building_rw_current": subordinate,
                "fk_special_building_rw_planned": subordinate,
                "seal_factor_rw_current": 20,
                "seal_factor_rw_planned": 70,
                "discharge_coefficient_rw_current": 30,
                "discharge_coefficient_rw_planned": 80,
            },
            schema="tww_od",
        )
        self.insert(
            "catchment_area",
            {
                "surface_area": 4,
                "fk_special_building_ww_current": upstream,
                "population_density_current": 20,
                "waste_water_production_current": 3,
            },
            schema="tww_od",
        )
        expected = {
            "surface_area": 10,
            "surface_imp": 2,
            "surface_red": 3,
            "surface_dim": 10,
            "surface_imp_dim": 7,
            "surface_red_dim": 8,
            "population": 0,
            "waste_water_production": 0,
        }
        self.assert_totals(totals, expected)

        self.update(
            "log_card", {"fk_next_special_building": card}, upstream, schema="tww_od"
        )
        expected.update(population=80, waste_water_production=3)
        self.assert_totals(totals, expected)

        # Two upstream cards in series and then in parallel.
        self.update(
            "log_card", {"fk_next_special_building": upstream}, tributary, schema="tww_od"
        )
        self.assert_totals(totals, expected)
        self.update(
            "log_card", {"fk_next_special_building": card}, tributary, schema="tww_od"
        )
        self.assert_totals(totals, expected)


if __name__ == "__main__":
    unittest.main()
