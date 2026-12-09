"""Regression tests for network following after topology refresh."""

from types import SimpleNamespace

import pytest
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapCanvas
from qgis.testing import start_app
from teksi_wastewater.tools.twwmaptools import TwwTreeMapTool
from teksi_wastewater.tools.twwnetwork import TwwGraphManager
from teksi_wastewater.utils.database_utils import DatabaseUtils


@pytest.fixture
def reach(monkeypatch):
    app = start_app()
    config = DatabaseUtils.databaseConfig
    for key, value in {
        "PGSERVICE": "pg_tww",
        "PGHOST": "db",
        "PGDATABASE": "tww",
        "PGUSER": "postgres",
        "PGPASS": "postgres",
    }.items():
        monkeypatch.setattr(config, key, value)

    with DatabaseUtils.PsycopgConnection() as conn:
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO tww_app.vw_tww_reach (identifier, progression3d_geometry)
            VALUES ('topology-refresh-test', ST_ForceCurve(ST_GeomFromText(
                'LINESTRING Z (2600000 1200000 100, 2600100 1200000 100)', 2056)))
            RETURNING obj_id
            """)
        reach_id = cur.fetchone()[0]
        cur.execute(
            "SELECT fk_reach_point_from, fk_reach_point_to FROM tww_od.reach WHERE obj_id = %s",
            (reach_id,),
        )
        from_id, to_id = cur.fetchone()
    DatabaseUtils.refresh_network_simple()

    try:
        yield app, reach_id, from_id, to_id
    finally:
        with DatabaseUtils.PsycopgConnection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM tww_app.vw_tww_reach WHERE obj_id = %s", (reach_id,))
        DatabaseUtils.refresh_network_simple()


def _database_nodes(from_id, to_id):
    with DatabaseUtils.PsycopgConnection() as conn:
        cur = conn.cursor()
        cur.execute(
            "SELECT obj_id, gid FROM tww_app.vw_network_node WHERE obj_id IN (%s, %s)",
            (from_id, to_id),
        )
        return dict(cur.fetchall())


def _layer(view, geom, geometry_type):
    uri = (
        f"service='pg_tww' key='gid' estimatedmetadata=true srid=2056 "
        f"type={geometry_type} checkPrimaryKeyUnicity='1' "
        f'table="tww_app"."{view}" ({geom})'
    )
    layer = QgsVectorLayer(uri, view, "postgres")
    assert layer.isValid(), uri
    return layer


def _snap(tool, point):
    tool.init_snapper()
    return tool.snapper.snapToMap(point)


@pytest.mark.qgis
@pytest.mark.parametrize(
    "warmed", [(), ("upstream",), ("downstream",), ("upstream", "downstream")]
)
def test_topology_refresh_preserves_network_following(reach, warmed):
    app, reach_id, from_id, to_id = reach
    points = {
        "upstream": (QgsPointXY(2600100, 1200000), to_id),
        "downstream": (QgsPointXY(2600000, 1200000), from_id),
    }

    node = _layer("vw_network_node", "situation_geometry", "Point")
    edge = _layer("vw_network_segment", "progression_geometry", "CompoundCurve")
    project = QgsProject.instance()
    project.addMapLayer(node, False)
    project.addMapLayer(edge, False)
    canvas = QgsMapCanvas()
    canvas.resize(800, 600)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2056"))
    canvas.setLayers([node, edge])
    canvas.setExtent(QgsRectangle(2599950, 1199950, 2600150, 1200050))
    canvas.show()
    app.processEvents()

    manager = TwwGraphManager()
    manager.setLayers(edge, node)
    iface = SimpleNamespace(mapCanvas=lambda: canvas, messageBar=lambda: None)
    tools = {direction: TwwTreeMapTool(iface, None, manager) for direction in points}

    def check_graph(ids):
        assert set(ids) == {from_id, to_id}
        assert manager.vertexIds[from_id] == ids[from_id]
        assert manager.vertexIds[to_id] == ids[to_id]
        assert manager.graph.has_edge(ids[from_id], ids[to_id])
        assert manager.graph.edges[ids[from_id], ids[to_id]]["baseFeature"] == reach_id

    def snapshot(direction, ids):
        point, obj_id = points[direction]
        match = _snap(tools[direction], point)
        fid = match.featureId() if match.isValid() else None
        result = {"valid": match.isValid(), "fid": fid, "expected": ids[obj_id]}
        if fid is not None:
            try:
                nodes, edges = manager.getTree(fid, direction == "upstream")
                result["nodes"] = sorted(n["objId"] for n in nodes)
                result["edges"] = sorted(e[2]["baseFeature"] for e in edges)
            except Exception as exc:
                result["error"] = f"{type(exc).__name__}: {exc}"
        print(direction, result, flush=True)
        return result

    try:
        before = _database_nodes(from_id, to_id)
        check_graph(before)
        for direction in warmed:
            initial = snapshot(direction, before)
            assert initial["fid"] == initial["expected"], initial
            assert initial["edges"] == [reach_id], initial

        messages = []
        manager.message_emitted.connect(lambda *args: messages.append(args))
        layer_changes = []
        node.dataChanged.connect(lambda: layer_changes.append("node"))
        edge.dataChanged.connect(lambda: layer_changes.append("edge"))
        manager.refresh()
        app.processEvents()

        after = _database_nodes(from_id, to_id)
        print(
            "database", before, after, "signals", layer_changes, "messages", messages, flush=True
        )
        assert before != after, "Expected the upstream SQL to allocate new gids"
        assert set(before.values()).isdisjoint(after.values())
        assert not any("failed" in str(message).lower() for message in messages), messages
        check_graph(after)

        actual = {direction: snapshot(direction, after) for direction in points}
        for direction, result in actual.items():
            assert result["fid"] == result["expected"], (warmed, direction, actual)
            assert result.get("nodes") == sorted([from_id, to_id]), actual
            assert result.get("edges") == [reach_id], actual
    finally:
        for tool in tools.values():
            tool.snapper = None
            tool.deleteLater()
        canvas.setLayers([])
        canvas.close()
        canvas.deleteLater()
        app.processEvents()
        project.removeMapLayer(node.id())
        project.removeMapLayer(edge.id())
