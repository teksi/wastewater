"""Network following after topology edits and repeated refreshes."""

from types import SimpleNamespace

import pytest
from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
)
from qgis.gui import QgsMapCanvas
from teksi_wastewater.tools.twwmaptools import TwwTreeMapTool
from teksi_wastewater.tools.twwnetwork import TwwGraphManager
from teksi_wastewater.utils.database_utils import DatabaseUtils

from .test_topology_refresh_974 import (  # noqa: F401 (pytest fixture)
    _layer,
    _snap,
    reach,
)


def _query(sql, params=()):
    with DatabaseUtils.PsycopgConnection() as conn:
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur.fetchall() if cur.description else []


@pytest.fixture
def network(reach):  # noqa: F811 (pytest fixture)
    app, reach_id, from_id, to_id = reach
    node = _layer("vw_network_node", "situation_geometry", "Point")
    edge = _layer("vw_network_segment", "progression_geometry", "CompoundCurve")
    project = QgsProject.instance()
    project.addMapLayer(node, False)
    project.addMapLayer(edge, False)
    canvas = QgsMapCanvas()
    canvas.resize(800, 600)
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2056"))
    canvas.setLayers([node, edge])
    canvas.setExtent(QgsRectangle(2599950, 1199950, 2600180, 1200080))
    canvas.show()
    app.processEvents()
    manager = TwwGraphManager()
    manager.setLayers(edge, node)
    iface = SimpleNamespace(mapCanvas=lambda: canvas, messageBar=lambda: None)
    tools = [TwwTreeMapTool(iface, None, manager) for _ in range(2)]
    try:
        yield app, manager, node, edge, tools, reach_id, from_id, to_id
    finally:
        for tool in tools:
            tool.snapper = None
            tool.deleteLater()
        canvas.setLayers([])
        canvas.close()
        canvas.deleteLater()
        app.processEvents()
        project.removeMapLayer(node.id())
        project.removeMapLayer(edge.id())


def _assert_consistent(manager, node, edge):
    database_nodes = dict(_query("SELECT obj_id, gid FROM tww_app.vw_network_node"))
    database_edges = {
        (a, b): gid
        for a, b, gid in _query(
            "SELECT from_obj_id, to_obj_id, gid FROM tww_app.vw_network_segment"
        )
    }
    assert {f["obj_id"]: f.id() for f in node.getFeatures()} == database_nodes
    assert {f.id() for f in edge.getFeatures()} == set(database_edges.values())
    assert manager.vertexIds == database_nodes
    assert set(manager.graph.nodes) == set(database_nodes.values())
    assert {
        (manager.graph.nodes[a]["objId"], manager.graph.nodes[b]["objId"]): data["feature"]
        for a, b, data in manager.graph.edges(data=True)
    } == database_edges
    return database_nodes


def _trace(manager, tool, point, start, expected, upstream):
    match = _snap(tool, point)
    assert match.isValid(), (point, start)
    assert match.featureId() == manager.vertexIds[start]
    nodes, edges = manager.getTree(match.featureId(), upstream)
    assert {n["objId"] for n in nodes} == set(expected)
    assert len(edges) == len(expected) - 1
    return edges


@pytest.mark.qgis
def test_refresh_after_add_move_delete_and_repeated_refresh(network):
    app, manager, node, edge, tools, reach_id, from_id, to_id = network
    start = QgsPointXY(2600000, 1200000)
    end = QgsPointXY(2600100, 1200000)
    old_mh = QgsPointXY(2600130, 1200000)
    new_mh = QgsPointXY(2600130, 1200030)
    moved_end = QgsPointXY(2600100, 1200030)
    messages = []
    manager.message_emitted.connect(lambda *args: messages.append(args))

    def refresh():
        messages.clear()
        manager.refresh()
        app.processEvents()
        assert len(messages) == 2 and all(m[0] == "Success" for m in messages), messages
        return _assert_consistent(manager, node, edge)

    def check_base(endpoint):
        _trace(manager, tools[0], start, from_id, {from_id, to_id}, False)
        _trace(manager, tools[1], endpoint, to_id, {from_id, to_id}, True)

    _assert_consistent(manager, node, edge)
    check_base(end)
    mh_id = None
    try:
        mh_id = _query("""INSERT INTO tww_app.vw_tww_wastewater_structure
            (identifier, situation3d_geometry) VALUES ('topology-refresh-test-manhole',
            ST_SetSRID(ST_MakePoint(2600130, 1200000), 2056)) RETURNING obj_id""")[0][0]
        wn_id = _query(
            "SELECT wn_obj_id FROM tww_app.vw_tww_wastewater_structure WHERE obj_id = %s",
            (mh_id,),
        )[0][0]
        assert wn_id
        _query(
            "UPDATE tww_app.vw_tww_reach SET rp_to_fk_wastewater_networkelement = %s WHERE obj_id = %s",
            (wn_id, reach_id),
        )
        ids = refresh()
        assert set(ids) == {from_id, to_id, wn_id}
        expected = {from_id, to_id, wn_id}
        _trace(manager, tools[0], start, from_id, expected, False)
        _trace(manager, tools[1], old_mh, wn_id, expected, True)

        _query(
            """UPDATE tww_app.vw_tww_wastewater_structure SET situation3d_geometry =
            ST_SetSRID(ST_MakePoint(2600130, 1200030), 2056) WHERE obj_id = %s""",
            (mh_id,),
        )
        ids = refresh()
        assert manager.graph.nodes[ids[wn_id]]["point"].distance(new_mh) < 0.01
        # Moving a structure also translates the connected reach point and reach.
        assert manager.graph.nodes[ids[to_id]]["point"].distance(moved_end) < 0.01
        assert not _snap(tools[1], end).isValid()
        assert not _snap(tools[1], old_mh).isValid()
        _trace(manager, tools[0], start, from_id, expected, False)
        _trace(manager, tools[1], new_mh, wn_id, expected, True)

        _query(
            "UPDATE tww_app.vw_tww_reach SET rp_to_fk_wastewater_networkelement = NULL WHERE obj_id = %s",
            (reach_id,),
        )
        _query("DELETE FROM tww_app.vw_tww_wastewater_structure WHERE obj_id = %s", (mh_id,))
        mh_id = None
        ids = refresh()
        assert set(ids) == {from_id, to_id}
        assert not _snap(tools[1], new_mh).isValid()
        assert not _snap(tools[1], end).isValid()
        # Disconnecting/deleting the manhole does not undo the geometry edit.
        assert manager.graph.nodes[ids[to_id]]["point"].distance(moved_end) < 0.01
        check_base(moved_end)

        for _ in range(5):
            previous = ids
            ids = refresh()
            assert set(previous.values()).isdisjoint(ids.values())
            check_base(moved_end)
    finally:
        if mh_id is not None:
            _query(
                "UPDATE tww_app.vw_tww_reach SET rp_to_fk_wastewater_networkelement = NULL WHERE obj_id = %s",
                (reach_id,),
            )
            _query("DELETE FROM tww_app.vw_tww_wastewater_structure WHERE obj_id = %s", (mh_id,))
