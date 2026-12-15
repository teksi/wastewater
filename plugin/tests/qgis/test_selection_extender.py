"""Check project availability when the plugin is enabled or a project is opened."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from qgis.core import QgsApplication, QgsProcessingProvider, QgsProject, QgsVectorLayer
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtWidgets import QAction, QMainWindow
from qgis.testing import start_app


class TestProvider(QgsProcessingProvider):
    __test__ = False

    def id(self):
        return "tww_test"

    def name(self):
        return "TWW test"


@pytest.fixture
def plugin_and_project(monkeypatch):
    app = start_app()
    monkeypatch.syspath_prepend(str(Path(QgsApplication.pkgDataPath()) / "python" / "plugins"))
    from teksi_wastewater import teksi_wastewater_plugin as module

    project = QgsProject.instance()
    project.clear()
    window = QMainWindow()
    canvas = QgsMapCanvas(window)
    iface = Mock()
    iface.mainWindow.return_value = window
    iface.mapCanvas.return_value = canvas

    # Isolate processing registration, graph construction and database checks.
    monkeypatch.setattr(module, "TwwProcessingProvider", TestProvider)
    monkeypatch.setattr(module.TwwGraphManager, "createGraph", Mock())
    plugin = module.TeksiWastewaterPlugin(iface)
    monkeypatch.setattr(plugin, "_get_main_menu_action", lambda: QAction(window))
    monkeypatch.setattr(plugin, "_configure_database_connection_config_from_tww_layer", Mock())
    monkeypatch.setattr(plugin, "tww_validity_check_startup", Mock())
    try:
        yield plugin, project, sorted(module.REQUIRED_LAYERS)
    finally:
        if hasattr(plugin, "selectionExtenderController"):
            project.clear()
            project.layersAdded.disconnect(plugin._on_layers_added)
            project.readProject.disconnect(plugin._check_tww_layers)
            project.cleared.disconnect(plugin._on_project_cleared)
            plugin.unload()
        project.clear()
        window.close()
        window.deleteLater()
        app.processEvents()


def add_layers(project, names):
    for name in names:
        layer = QgsVectorLayer("Point?crs=EPSG:2056", name, "memory")
        assert layer.isValid()
        project.addMapLayer(layer, False)


def assert_action_state(plugin, available):
    assert plugin._tww_available == available
    assert plugin.connectNetworkElementsAction.isEnabled() == available
    assert all(action.isEnabled() == available for action in plugin.toolbarButtons)


@pytest.mark.qgis
@pytest.mark.parametrize("preloaded", [True, False])
def test_selection_extender_availability(plugin_and_project, preloaded):
    plugin, project, names = plugin_and_project
    if preloaded:
        add_layers(project, names)
    else:
        add_layers(project, names[:-1])

    plugin.initGui()
    assert_action_state(plugin, preloaded)

    if not preloaded:
        add_layers(project, names[-1:])

    assert_action_state(plugin, True)
    add_layers(project, ["unrelated"])
    assert_action_state(plugin, True)

    project.clear()
    assert_action_state(plugin, False)
    add_layers(project, names)
    assert_action_state(plugin, True)
