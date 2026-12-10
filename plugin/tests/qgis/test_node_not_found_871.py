"""Regression tests for a missing node in the upstream/downstream map tool."""

from types import SimpleNamespace
from unittest.mock import Mock

import networkx as nx
import pytest
from qgis.core import Qgis, QgsPointXY
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QApplication
from qgis.testing import start_app
from teksi_wastewater.tools.twwmaptools import TwwTreeMapTool
from teksi_wastewater.tools.twwnetwork import TwwGraphManager


@pytest.fixture
def tree_tool():
    app = start_app()
    canvas = QgsMapCanvas()
    message_bar = Mock()
    iface = SimpleNamespace(mapCanvas=lambda: canvas, messageBar=lambda: message_bar)
    manager = TwwGraphManager()
    manager.graph = nx.DiGraph()
    manager.graph.add_node(1, objId="start")
    manager.graph.add_node(2, objId="end")
    manager.graph.add_edge(1, 2, weight=1, feature=10)
    manager.dirty = False
    manager.getEdgeGeometry = Mock(return_value=[[QgsPointXY(0, 0), QgsPointXY(1, 1)]])
    tool = TwwTreeMapTool(iface, None, manager)
    original_band = tool.rubberBand
    tool.rubberBand = Mock()
    results = []
    tool.treeChanged.connect(lambda nodes, edges: results.append((nodes, edges)))
    assert QApplication.overrideCursor() is None
    try:
        yield tool, manager, message_bar, results
    finally:
        while QApplication.overrideCursor() is not None:
            QApplication.restoreOverrideCursor()
        tool.rubberBand = original_band
        tool.deleteLater()
        canvas.close()
        canvas.deleteLater()
        app.processEvents()


def _cursor_shape():
    cursor = QApplication.overrideCursor()
    return None if cursor is None else cursor.shape()


@pytest.mark.qgis
@pytest.mark.parametrize("direction,start", [("downstream", 1), ("upstream", 2)])
@pytest.mark.parametrize("previous_cursor", [False, True])
def test_missing_node_warns_and_allows_next_query(tree_tool, direction, start, previous_cursor):
    tool, manager, message_bar, results = tree_tool
    tool.setDirection(direction)
    if previous_cursor:
        QApplication.setOverrideCursor(Qt.CursorShape.CrossCursor)
    original_cursor = _cursor_shape()

    # The initial valid query establishes a previously displayed result.
    tool.getTree(start)
    assert len(results) == 1
    assert {n["objId"] for n in results[0][0]} == {"start", "end"}
    assert len(results[0][1]) == 1
    assert _cursor_shape() == original_cursor
    tool.rubberBand.reset_mock()
    manager.getEdgeGeometry.reset_mock()

    # Real NetworkX raises NodeNotFound; the map tool must handle it.
    tool.getTree(999)
    assert _cursor_shape() == original_cursor
    message_bar.pushMessage.assert_called_once()
    assert message_bar.pushMessage.call_args.args[2] == Qgis.Warning
    assert "not in the network graph" in message_bar.pushMessage.call_args.args[1]
    assert len(results) == 1
    manager.getEdgeGeometry.assert_not_called()
    tool.rubberBand.reset.assert_not_called()
    tool.rubberBand.addGeometry.assert_not_called()

    # No graph rebuild or restart is needed for the next valid selection.
    tool.getTree(start)
    assert len(results) == 2
    assert results[1] == results[0]
    assert _cursor_shape() == original_cursor
    message_bar.pushMessage.assert_called_once()


@pytest.mark.qgis
def test_unexpected_error_restores_cursor_without_masking_error(tree_tool):
    tool, manager, message_bar, results = tree_tool
    QApplication.setOverrideCursor(Qt.CursorShape.CrossCursor)
    original_cursor = _cursor_shape()
    manager.getEdgeGeometry.side_effect = RuntimeError("geometry failure")

    with pytest.raises(RuntimeError, match="geometry failure"):
        tool.getTree(1)

    assert _cursor_shape() == original_cursor
    assert not results
    message_bar.pushMessage.assert_not_called()
