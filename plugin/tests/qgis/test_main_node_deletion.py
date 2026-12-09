import os

import psycopg2
import pytest
from qgis.core import QgsDataSourceUri, QgsFeatureRequest, QgsVectorLayer
from qgis.testing import start_app


@pytest.mark.qgis
def test_delete_main_node_through_postgres_provider():
    start_app()
    password = os.environ.get("POSTGRES_PASSWORD", "postgres")
    conn = psycopg2.connect(host="db", dbname="tww", user="postgres", password=password)
    structure = None
    try:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO tww_app.vw_tww_wastewater_structure
                (identifier, ws_type, situation3d_geometry, wn_bottom_level, co_level)
                VALUES ('QGIS main test', 'manhole',
                ST_SetSRID(ST_MakePoint(2600000,1200000),2056),400,405)
                RETURNING obj_id, wn_obj_id"""
            )
            structure, main = cur.fetchone()
            cur.execute(
                """INSERT INTO tww_app.vw_tww_wastewater_node
                (identifier, fk_wastewater_structure, situation3d_geometry, bottom_level)
                VALUES ('QGIS remaining', %s,
                ST_SetSRID(ST_MakePoint(2600001,1200001,401),2056),401)
                RETURNING obj_id""",
                (structure,),
            )
            remaining = cur.fetchone()[0]
        conn.commit()

        uri = QgsDataSourceUri()
        uri.setConnection("db", "5432", "tww", "postgres", password)
        uri.setDataSource("tww_app", "vw_tww_wastewater_node", "situation3d_geometry", "", "obj_id")
        nodes = QgsVectorLayer(uri.uri(False), "nodes", "postgres")
        assert nodes.isValid()
        request = QgsFeatureRequest().setFilterExpression(f'"obj_id" = \'{main}\'')
        feature = next(nodes.getFeatures(request))
        assert nodes.startEditing()
        assert nodes.deleteFeature(feature.id())
        nodes.rollBack()
        assert next(nodes.getFeatures(request)).isValid()

        assert nodes.startEditing()
        feature = next(nodes.getFeatures(request))
        assert nodes.deleteFeature(feature.id())
        assert nodes.commitChanges(), nodes.commitErrors()

        uri.setDataSource(
            "tww_app", "vw_tww_wastewater_structure", "situation3d_geometry", "", "obj_id"
        )
        structures = QgsVectorLayer(uri.uri(False), "structures", "postgres")
        assert structures.isValid()
        request = QgsFeatureRequest().setFilterExpression(f'"obj_id" = \'{structure}\'')
        feature = next(structures.getFeatures(request))
        assert feature["wn_obj_id"] == remaining
        assert feature["wn_bottom_level"] == 401
        assert feature.geometry().asPoint().x() == 2600001
        assert feature.geometry().asPoint().y() == 1200001
    finally:
        conn.rollback()
        if structure is not None:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM tww_od.wastewater_structure WHERE obj_id = %s", (structure,)
                )
            conn.commit()
        conn.close()
