import logging
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from qgis.testing import start_app, unittest
from teksi_wastewater.interlis import config
from teksi_wastewater.interlis.interlis_importer_exporter import (
    InterlisImporterExporter,
)
from teksi_wastewater.interlis.interlis_model_mapping.interlis_exporter_to_intermediate_schema import (
    InterlisExporterToIntermediateSchema,
)
from teksi_wastewater.interlis.utils.ili2db import InterlisTools
from teksi_wastewater.interlis.utils.various import InterlisImporterExporterError
from teksi_wastewater.utils.database_utils import DatabaseUtils

# Display logging in unittest output
logger = logging.getLogger()
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(sys.stdout)
handler.setLevel(logging.DEBUG)
logger.addHandler(handler)


start_app()

PG_PORT = os.getenv("PG_PORT", 5432)

MINIMAL_DATASET_DSS = "minimal-dataset-DSS.xtf"
MINIMAL_DATASET_ORGANISATION_ARBON_ONLY = "minimal-dataset-organisation-arbon-only.xtf"
MINIMAL_DATASET_SIA405_ABWASSER = "minimal-dataset-SIA405-ABWASSER.xtf"
MINIMAL_DATASET_SIA405_ABWASSER_MODIFIED = "minimal-dataset-SIA405-ABWASSER-modified.xtf"
MINIMAL_DATASET_KEK_MANHOLE_DAMAGE = "minimal-dataset-VSA-KEK-manhole-damage.xtf"
TEST_DATASET_DSS = "test-dataset-DSS.xtf"
TEST_DATASET_ORGANISATIONS = "test-dataset-organisations.xtf"


class TestInterlis(unittest.TestCase):
    def _get_data_filename(self, name):
        return os.path.join(
            os.path.dirname(__file__),
            "data",
            name,
        )

    def _get_output_filename(self, name):

        directory = os.path.join(os.path.dirname(__file__), "output")
        if not os.path.exists(directory):
            os.makedirs(directory)

        return os.path.join(directory, name)

    @staticmethod
    def _get_xtf_object(xtf_file, topicname, classname, tid):
        # from xml file
        tree = ET.parse(xtf_file)
        root = tree.getroot()

        def get_namespace(element):
            m = re.match(r"\{.*\}", element.tag)
            return m.group(0) if m else ""

        namespace = get_namespace(root)

        interlis_objects = root.findall(
            "./{0}DATASECTION/{0}{1}/{0}{1}.{2}".format(namespace, topicname, classname)
        )

        for interlis_object in interlis_objects:
            xml_tid = interlis_object.attrib.get("TID", None)

            if xml_tid == tid:
                return interlis_object

        return None

    @staticmethod
    def _get_xtf_object_node_text(
        xtf_file, topicname: str, classname: str, tid: str, attributename: str
    ) -> str:

        # from xml file
        tree = ET.parse(xtf_file)
        root = tree.getroot()

        def get_namespace(element):
            m = re.match(r"\{.*\}", element.tag)
            return m.group(0) if m else ""

        namespace: str = get_namespace(root)

        # findtext with Clark Notation: https://de.wikipedia.org/wiki/Namensraum_(XML)#Namensraum-Notation_nach_James_Clark
        return root.findtext(
            f"./{namespace}DATASECTION/{namespace}{topicname}"
            f"/{namespace}{topicname}.{classname}[@TID='{tid}']"
            f"/{namespace}{attributename}"
        )

    def setUp(self):
        DatabaseUtils.databaseConfig.PGHOST = "db"
        DatabaseUtils.databaseConfig.PGDATABASE = "tww"
        DatabaseUtils.databaseConfig.PGUSER = "postgres"
        DatabaseUtils.databaseConfig.PGPASS = "postgres"
        DatabaseUtils.databaseConfig.PGPORT = str(PG_PORT)

    def _check_partial_dss_export(self, exporter):
        catchment = "ch080qwzEZ001008"
        seed = "ch080qwzAK000001"
        card = "ch080qwzSK000002"
        selection = [
            seed,
            "ch080qwzAK000037",
            "ch080qwzAK000043",
            "ch080qwzAK001117",
            "ch080qwzAK001206",
        ]
        roles = (
            "sbw_rw_geplantref",
            "sbw_rw_istref",
            "sbw_sw_geplantref",
            "sbw_sw_istref",
        )
        stations = ("ch080qwzMS001262", "ch080qwzMS001263")
        mapper = InterlisExporterToIntermediateSchema

        with DatabaseUtils.PsycopgConnection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT fk_wastewater_networkelement_rw_planned, fk_special_building_rw_planned, "
                "fk_special_building_rw_current, fk_special_building_ww_planned, "
                "fk_special_building_ww_current FROM tww_od.catchment_area WHERE obj_id=%s",
                (catchment,),
            )
            original_catchment = cur.fetchone()
            self.assertIsNotNone(original_catchment)
            cur.execute(
                "SELECT obj_id, fk_wastewater_structure FROM tww_od.measuring_point "
                "WHERE obj_id IN (%s,%s)",
                stations,
            )
            original_stations = dict(cur.fetchall())
            self.assertEqual(set(original_stations), set(stations))
            cur.execute(
                "SELECT fk_wastewater_structure FROM tww_od.wastewater_networkelement "
                "WHERE obj_id=%s",
                (seed,),
            )
            structure = cur.fetchone()[0]
            self.assertIsNotNone(structure)

        def update_catchment(values):
            with DatabaseUtils.PsycopgConnection() as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE tww_od.catchment_area SET fk_wastewater_networkelement_rw_planned=%s, "
                    "fk_special_building_rw_planned=%s, fk_special_building_rw_current=%s, "
                    "fk_special_building_ww_planned=%s, fk_special_building_ww_current=%s "
                    "WHERE obj_id=%s",
                    (*values, catchment),
                )
                self.assertEqual(cur.rowcount, 1)
                conn.commit()

        def update_station(station, parent):
            with DatabaseUtils.PsycopgConnection() as conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE tww_od.measuring_point SET fk_wastewater_structure=%s WHERE obj_id=%s",
                    (parent, station),
                )
                self.assertEqual(cur.rowcount, 1)
                conn.commit()

        with TemporaryDirectory() as directory:

            def export(name, ids, missing=False):
                requested = Path(directory) / f"{name}.xtf"
                output = requested.with_name(f"{requested.stem}_{config.MODEL_NAME_DSS}.xtf")
                kwargs = dict(
                    xtf_file_output=str(requested),
                    export_models=[config.MODEL_NAME_DSS],
                    selected_ids=ids,
                    limit_to_selection=True,
                    user_interaction=False,
                )
                with patch.object(
                    mapper,
                    "_diagnose_export_dependencies",
                    autospec=True,
                    side_effect=mapper._diagnose_export_dependencies,
                ) as diagnose:
                    if missing:
                        with self.assertRaises(InterlisImporterExporterError) as caught:
                            exporter.interlis_export(**kwargs)
                        diagnose.assert_called_once()
                        self.assertFalse(output.exists())
                        self.assertTrue(Path(caught.exception.log_path).is_file())
                        self.assertEqual(
                            DatabaseUtils.fetchone(
                                "SELECT count(*) FROM tww_app_pg2ili.einzugsgebiet"
                            )[0],
                            0,
                        )
                        return caught.exception.additional_text
                    exporter.interlis_export(**kwargs)
                    diagnose.assert_not_called()
                self.assertTrue(output.is_file())
                return output

            def association_count():
                return DatabaseUtils.fetchone(
                    "SELECT count(*) FROM tww_app_pg2ili.messstelle_referenzstelleassoc"
                )[0]

            try:
                update_catchment((seed, card, card, card, card))
                error = export("missing-dependencies", [seed], missing=True)
                for role in roles:
                    self.assertIn(f"einzugsgebiet.{role}", error)
                self.assertIn(card, error)
                self.assertIn("ueberlauf.ueberlaufnachref", error)
                self.assertNotIn("messstelle_referenzstelleassoc", error)

                partial = export("complete-selection", selection)
                obj = self._get_xtf_object(
                    partial, config.TOPIC_NAME_DSS, "Einzugsgebiet", catchment
                )
                self.assertIsNotNone(obj)
                references = {
                    child.tag.rsplit("}", 1)[-1].lower(): child.get("REF") for child in obj
                }
                for role in roles:
                    self.assertEqual(references[role], card)
                self.assertIsNotNone(
                    self._get_xtf_object(partial, config.TOPIC_NAME_DSS, "Stammkarte", card)
                )
                nodes = {
                    node.get("TID")
                    for node in ET.parse(partial).getroot().iter()
                    if node.tag.rsplit(".", 1)[-1].lower() == "abwasserknoten"
                }
                self.assertEqual(nodes, set(selection))
                self.assertEqual(association_count(), 0)
                exporter._import_validate_xtf_file(str(partial))

                update_station(stations[0], structure)
                error = export("missing-station", selection, missing=True)
                self.assertIn("messstelle_referenzstelleassoc.", error)
                self.assertIn(stations[1], error)

                update_station(stations[1], structure)
                export("complete-station-association", selection)
                self.assertEqual(association_count(), 1)
            finally:
                update_catchment(original_catchment)
                for station, parent in original_stations.items():
                    update_station(station, parent)

    def test_dss_dataset_import_export(self):
        # Import organisation
        xtf_file_input = self._get_data_filename(TEST_DATASET_ORGANISATIONS)
        interlisImporterExporter = InterlisImporterExporter()
        interlisImporterExporter.interlis_import(xtf_file_input=xtf_file_input)

        # Import testdataset dss
        xtf_file_input = self._get_data_filename(TEST_DATASET_DSS)
        interlisImporterExporter = InterlisImporterExporter()
        interlisImporterExporter.interlis_import(xtf_file_input=xtf_file_input)

        self._check_partial_dss_export(interlisImporterExporter)

        # new location for this check
        # check if urgency_figure is imported
        result = DatabaseUtils.fetchone(
            "SELECT urgency_figure FROM tww_od.wastewater_structure WHERE obj_id='ch080qwzVE000019';"
        )
        self.assertIsNotNone(result)
        self.assertEqual(result[0], 50)

        # Export minimal dss
        export_xtf_file = self._get_output_filename("export_minimal_dss_dataset.xtf")
        interlisImporterExporter.interlis_export(
            xtf_file_output=self._get_output_filename(export_xtf_file),
            export_models=[config.MODEL_NAME_DSS],
            logs_next_to_file=True,
            user_interaction=False,
        )

    def test_get_xtf_models(self):
        xtf_file_input = self._get_data_filename(MINIMAL_DATASET_DSS)
        models = InterlisTools.get_xtf_models(xtf_file=xtf_file_input)
        self.assertCountEqual(models, [config.MODEL_NAME_DSS])

        xtf_file_input = self._get_data_filename(MINIMAL_DATASET_SIA405_ABWASSER)
        models = InterlisTools.get_xtf_models(xtf_file=xtf_file_input)
        self.assertCountEqual(models, [config.MODEL_NAME_SIA405_ABWASSER])

        xtf_file_input = self._get_data_filename(MINIMAL_DATASET_ORGANISATION_ARBON_ONLY)
        models = InterlisTools.get_xtf_models(xtf_file=xtf_file_input)
        self.assertCountEqual(models, [config.MODEL_NAME_SIA405_BASE_ABWASSER])

        xtf_file_input = self._get_data_filename(TEST_DATASET_DSS)
        models = InterlisTools.get_xtf_models(xtf_file=xtf_file_input)
        self.assertCountEqual(
            models,
            ["Units", "Base", config.MODEL_NAME_SIA405_BASE_ABWASSER, config.MODEL_NAME_DSS],
        )

        xtf_file_input = self._get_data_filename(TEST_DATASET_ORGANISATIONS)
        models = InterlisTools.get_xtf_models(xtf_file=xtf_file_input)
        self.assertCountEqual(models, [config.MODEL_NAME_SIA405_BASE_ABWASSER])

        xtf_file_input = self._get_data_filename(MINIMAL_DATASET_KEK_MANHOLE_DAMAGE)
        models = InterlisTools.get_xtf_models(xtf_file=xtf_file_input)
        self.assertCountEqual(models, [config.MODEL_NAME_VSA_KEK])
