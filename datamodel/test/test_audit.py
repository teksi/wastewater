import os
import unittest

try:
    import psycopg
except ImportError:
    import psycopg2 as psycopg

from .utils import DEFAULT_PG_SERVICE, DbTestBase


class TestAudit(unittest.TestCase, DbTestBase):
    @classmethod
    def setUpClass(cls):
        pgservice = os.environ.get("PGSERVICE") or DEFAULT_PG_SERVICE
        cls.conn = psycopg.connect(f"service={pgservice}")

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        cls.conn.close()

    def tearDown(self):
        self.conn.rollback()

    def _capture_warnings(self, sql, params=None):
        warnings = []
        with self.conn.cursor() as cur:
            if hasattr(self.conn, "add_notice_handler"):

                def _on_notice(diag):
                    if (diag.severity_nonlocalized or diag.severity) == "WARNING":
                        warnings.append(diag.message_primary)

                self.conn.add_notice_handler(_on_notice)
                try:
                    cur.execute(sql, params)
                finally:
                    self.conn.remove_notice_handler(_on_notice)
            else:
                del self.conn.notices[:]
                cur.execute(sql, params)
                warnings.extend(n for n in self.conn.notices if "WARNING:" in n)
        return warnings

    def test_no_instead_rules_on_tww_app_views(self):
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT n.nspname || '.' || c.relname, r.rulename, r.ev_type
                FROM pg_catalog.pg_rewrite r
                JOIN pg_catalog.pg_class c ON c.oid = r.ev_class
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'tww_app'
                  AND r.is_instead
                  AND r.rulename <> '_RETURN'
                  AND r.ev_type IN ('2', '3', '4')
                  AND r.ev_enabled <> 'D'
                ORDER BY c.relname, r.rulename
                """
            )
            rules = cur.fetchall()
        self.assertEqual(
            rules,
            [],
            f"Active DO INSTEAD rules bypass INSTEAD OF audit triggers: {rules}",
        )

    def test_vw_tww_reach_delete_audited(self):
        warnings = self._capture_warnings(
            "SELECT tww_app.audit_view("
            "'tww_app.vw_tww_reach', true, '{}'::text[], '{obj_id}'::text[])"
        )
        self.assertEqual(warnings, [])

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.tgname
                FROM pg_catalog.pg_trigger t
                WHERE t.tgrelid = 'tww_app.vw_tww_reach'::regclass
                  AND NOT t.tgisinternal
                ORDER BY t.tgname
                """
            )
            trigger_names = [row[0] for row in cur.fetchall()]
        self.assertIn("audit_trigger_row", trigger_names)
        self.assertIn("vw_tww_reach_delete", trigger_names)
        self.assertLess(
            trigger_names.index("audit_trigger_row"),
            trigger_names.index("vw_tww_reach_delete"),
        )

        row = {
            "clear_height": 100,
            "coefficient_of_friction": 10,
            "ws_identifier": "audit_test_reach",
            "ch_usage_current": 4514,
            "progression3d_geometry": self.execute(
                "ST_ForceCurve(ST_SetSrid(ST_MakeLine("
                "ST_MakePoint(3000000, 1500000, 'NaN'), "
                "ST_MakePoint(3000001, 1500001, 'NaN')), 2056))"
            ),
        }
        obj_id = self.insert("vw_tww_reach", row)
        self.delete("vw_tww_reach", obj_id)

        self.assertIsNone(self.select("reach", obj_id, schema="tww_od"))

        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT action, row_data -> 'obj_id', row_data -> 'clear_height'
                FROM tww_sys.logged_actions
                WHERE schema_name = 'tww_app'
                  AND table_name = 'vw_tww_reach'
                  AND action = 'D'
                  AND row_data -> 'obj_id' = %s
                """,
                [obj_id],
            )
            logged = cur.fetchall()
        self.assertEqual(len(logged), 1)
        self.assertEqual(logged[0], ("D", obj_id, "100"))

    def test_audit_view_warns_on_instead_rule(self):
        with self.conn.cursor() as cur:
            cur.execute(
                """
                CREATE VIEW tww_app.vw_test_audit_rule_warning AS
                SELECT obj_id FROM tww_od.reach;

                CREATE RULE vw_test_audit_rule_warning_delete
                  AS ON DELETE TO tww_app.vw_test_audit_rule_warning
                  DO INSTEAD (
                    DELETE FROM tww_od.reach WHERE obj_id = OLD.obj_id;
                  );
                """
            )
        warnings = self._capture_warnings(
            "SELECT tww_app.audit_view("
            "'tww_app.vw_test_audit_rule_warning', true, '{}'::text[], '{obj_id}'::text[])"
        )
        self.assertEqual(len(warnings), 1)
        self.assertIn("vw_test_audit_rule_warning", warnings[0])
        self.assertIn("vw_test_audit_rule_warning_delete", warnings[0])
        self.assertIn("DELETE", warnings[0])


if __name__ == "__main__":
    unittest.main()
