import os
import unittest

try:
    import psycopg
except ImportError:
    import psycopg2 as psycopg

from .utils import DEFAULT_PG_SERVICE


class TestMainNodeDeletion(unittest.TestCase):
    def test_reselect_deleted_main_node(self):
        with psycopg.connect(
            f"service={os.environ.get('PGSERVICE') or DEFAULT_PG_SERVICE}"
        ) as conn:
            try:
                for table in (
                    "tww_app.vw_tww_wastewater_node",
                    "tww_od.wastewater_networkelement",
                    "tww_od.wastewater_node",
                ):
                    with self.subTest(table=table), conn.cursor() as cur:
                        cur.execute(
                            """INSERT INTO tww_app.vw_tww_wastewater_structure
                            (identifier, ws_type, situation3d_geometry, wn_bottom_level, co_level)
                            VALUES ('Main node test', 'manhole',
                            ST_SetSRID(ST_MakePoint(2600000,1200000),2056),400,405)
                            RETURNING obj_id, wn_obj_id"""
                        )
                        structure, main = cur.fetchone()
                        cur.execute(
                            """INSERT INTO tww_app.vw_tww_wastewater_node
                            (identifier, fk_wastewater_structure, situation3d_geometry, bottom_level)
                            VALUES ('Remaining node', %s,
                            ST_SetSRID(ST_MakePoint(2600001,1200001,401),2056),401)
                            RETURNING obj_id""",
                            (structure,),
                        )
                        remaining = cur.fetchone()[0]
                        snapshot = """SELECT to_jsonb(wn), to_jsonb(ne)
                            FROM tww_od.wastewater_node wn
                            JOIN tww_od.wastewater_networkelement ne USING (obj_id)
                            WHERE wn.obj_id = %s"""
                        cur.execute(snapshot, (remaining,))
                        before = cur.fetchone()
                        cur.execute("SAVEPOINT before_delete")
                        cur.execute(f"DELETE FROM {table} WHERE obj_id = %s", (main,))
                        cur.execute(
                            """SELECT wn_obj_id, wn_bottom_level
                            FROM tww_app.vw_tww_wastewater_structure WHERE obj_id = %s""",
                            (structure,),
                        )
                        self.assertEqual(cur.fetchone(), (remaining, 401))
                        cur.execute(snapshot, (remaining,))
                        self.assertEqual(cur.fetchone(), before)
                        cur.execute("ROLLBACK TO SAVEPOINT before_delete")
                        cur.execute(
                            """SELECT fk_main_wastewater_node FROM tww_od.wastewater_structure
                            WHERE obj_id = %s""",
                            (structure,),
                        )
                        self.assertEqual(cur.fetchone()[0], main)
                        cur.execute(
                            """UPDATE tww_od.wastewater_structure
                            SET fk_main_wastewater_node = NULL WHERE obj_id = %s""",
                            (structure,),
                        )
                        cur.execute(
                            """SELECT fk_main_wastewater_node FROM tww_od.wastewater_structure
                            WHERE obj_id = %s""",
                            (structure,),
                        )
                        self.assertIsNone(cur.fetchone()[0])
                        conn.rollback()
            finally:
                conn.rollback()
