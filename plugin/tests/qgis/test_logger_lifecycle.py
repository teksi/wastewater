"""Regression tests for plugin-owned logging handlers (issue #1207)."""

import logging
from pathlib import Path
from unittest.mock import Mock

import pytest
from qgis.core import QgsApplication, QgsProcessingProvider, QgsProject
from qgis.gui import QgsMapCanvas, QgsMessageBar
from qgis.PyQt.QtCore import QSettings
from qgis.PyQt.QtWidgets import QAction, QMainWindow
from qgis.testing import start_app


class TestProvider(QgsProcessingProvider):
    __test__ = False

    def id(self):
        return "tww_logger_test"

    def name(self):
        return "TWW logger test"


@pytest.fixture
def logger_environment(monkeypatch, tmp_path):
    app = start_app()
    monkeypatch.syspath_prepend(str(Path(QgsApplication.pkgDataPath()) / "python" / "plugins"))
    from teksi_wastewater import teksi_wastewater_plugin as module
    from teksi_wastewater.gui.twwsettingsdialog import TwwSettingsDialog

    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue("/TWW/LogFile", str(tmp_path / "plugin.log"))
    settings.setValue("/TWW/LogLevel", "Warning")
    settings.setValue("/TWW/DeveloperMode", False)
    monkeypatch.setattr(module, "QSettings", lambda *args: QSettings(*args) if args else settings)
    # initLogger also reads the metadata file using QSettings.Format.
    monkeypatch.setattr(module.QSettings, "Format", QSettings.Format, raising=False)
    monkeypatch.setattr(TwwSettingsDialog, "settings", settings)
    monkeypatch.setattr(module, "TwwProcessingProvider", TestProvider)
    monkeypatch.setattr(module.TwwGraphManager, "createGraph", Mock())

    project = QgsProject.instance()
    project.clear()
    window = QMainWindow()
    canvas = QgsMapCanvas(window)
    bar = QgsMessageBar(window)
    iface = Mock()
    iface.mainWindow.return_value = window
    iface.mapCanvas.return_value = canvas
    iface.messageBar.return_value = bar

    logger = logging.getLogger("teksi_wastewater")
    legacy_logger = logging.getLogger("tww")
    legacy_handlers = list(legacy_logger.handlers)
    legacy_level = legacy_logger.level
    legacy_file_handler = getattr(legacy_logger, "twwFileHandler", None)
    previous_handlers = list(logger.handlers)
    previous_level = logger.level
    previous_attrs = {
        name: getattr(logger, name)
        for name in ("twwFileHandler", "twwQgsLogHandler", "fileHandler")
        if hasattr(logger, name)
    }
    for handler in previous_handlers:
        logger.removeHandler(handler)
    for name in previous_attrs:
        delattr(logger, name)

    external = logging.FileHandler(tmp_path / "external.log")
    logger.addHandler(external)
    events = []

    def receive(message, tag, level):
        if tag == "tww":
            events.append(message)

    QgsApplication.messageLog().messageReceived.connect(receive)

    def create_plugin():
        plugin = module.TeksiWastewaterPlugin(iface)
        monkeypatch.setattr(plugin, "_get_main_menu_action", lambda: QAction(window))
        monkeypatch.setattr(plugin, "_configure_database_connection_config_from_tww_layer", Mock())
        monkeypatch.setattr(plugin, "tww_validity_check_startup", Mock())
        return plugin

    def disconnect_project(plugin):
        project.layersAdded.disconnect(plugin._on_layers_added)
        project.readProject.disconnect(plugin._check_tww_layers)
        project.cleared.disconnect(plugin._on_project_cleared)

    try:
        yield module, TwwSettingsDialog, settings, logger, external, events, create_plugin, disconnect_project
    finally:
        QgsApplication.messageLog().messageReceived.disconnect(receive)
        for handler in list(legacy_logger.handlers):
            if handler not in legacy_handlers:
                legacy_logger.removeHandler(handler)
                handler.close()
        if legacy_file_handler is not None:
            legacy_logger.twwFileHandler = legacy_file_handler
        elif hasattr(legacy_logger, "twwFileHandler"):
            del legacy_logger.twwFileHandler
        legacy_logger.setLevel(legacy_level)
        for handler in list(logger.handlers):
            logger.removeHandler(handler)
            handler.close()
        for name in ("twwFileHandler", "twwQgsLogHandler", "fileHandler"):
            if hasattr(logger, name):
                delattr(logger, name)
        for name, handler in previous_attrs.items():
            setattr(logger, name, handler)
        for handler in previous_handlers:
            logger.addHandler(handler)
        logger.setLevel(previous_level)
        project.clear()
        window.close()
        window.deleteLater()
        app.processEvents()


@pytest.mark.qgis
def test_logger_reload(logger_environment, tmp_path):
    _, _, _, logger, external, events, create_plugin, disconnect_project = logger_environment
    for i in range(3):
        plugin = create_plugin()
        plugin.initGui()
        try:
            plugin.initLogger()
            token = f"logger-reload-{i}"
            logging.getLogger("teksi_wastewater.utils").warning(token)
            assert sum(token in message for message in events) == 1
            assert (tmp_path / "plugin.log").read_text().count(token) == 1
            owned = next(
                h
                for h in logger.handlers
                if h is not external and isinstance(h, logging.FileHandler)
            )
        finally:
            disconnect_project(plugin)
            plugin.unload()
        assert logger.handlers == [external]
        assert owned.stream is None
        assert external.stream is not None


@pytest.mark.qgis
def test_logger_settings(logger_environment, tmp_path):
    _, dialog_class, _, logger, external, events, create_plugin, _ = logger_environment
    plugin = create_plugin()
    old = next(
        h for h in logger.handlers if h is not external and isinstance(h, logging.FileHandler)
    )
    dialog = dialog_class()
    dialog.mGbLogToFile.setChecked(True)
    dialog.mLogFile.setText(str(tmp_path / "new.log"))
    dialog.mCbLogLevel.setCurrentIndex(dialog.mCbLogLevel.findText(dialog.tr("Debug")))
    dialog.accept()
    assert old.stream is None
    assert logger.level == logging.DEBUG
    logger.debug("logger-settings-token")
    assert (tmp_path / "new.log").read_text().count("logger-settings-token") == 1
    assert sum("logger-settings-token" in message for message in events) == 1
    assert "logger-settings-token" not in (tmp_path / "plugin.log").read_text()
    current = next(
        h for h in logger.handlers if h is not external and isinstance(h, logging.FileHandler)
    )
    dialog = dialog_class()
    dialog.mGbLogToFile.setChecked(False)
    dialog.accept()
    assert current.stream is None
    assert not any(
        isinstance(h, logging.FileHandler) and h is not external for h in logger.handlers
    )
    assert plugin.logger is logger


@pytest.mark.qgis
def test_logger_constructor_failure(logger_environment, monkeypatch):
    module, _, _, logger, external, _, create_plugin, _ = logger_environment
    monkeypatch.setattr(module, "setup_i18n", Mock(side_effect=RuntimeError("translation failed")))
    with pytest.raises(RuntimeError, match="translation failed"):
        create_plugin()
    assert logger.handlers == [external]
    assert external.stream is not None


@pytest.mark.qgis
def test_logger_unload_failure(logger_environment, monkeypatch):
    _, _, _, logger, external, _, create_plugin, disconnect_project = logger_environment
    plugin = create_plugin()
    plugin.initGui()
    owned = next(
        h for h in logger.handlers if h is not external and isinstance(h, logging.FileHandler)
    )
    disconnect_project(plugin)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(
                plugin.toolbar, "removeAction", Mock(side_effect=RuntimeError("unload failed"))
            )
            with pytest.raises(RuntimeError, match="unload failed"):
                plugin.unload()
        assert logger.handlers == [external]
        assert owned.stream is None
        assert external.stream is not None
    finally:
        plugin.unload()


@pytest.mark.qgis
def test_logger_gui_init_failure(logger_environment, monkeypatch):
    _, _, _, logger, external, _, create_plugin, _ = logger_environment
    plugin = create_plugin()
    owned = next(
        h for h in logger.handlers if h is not external and isinstance(h, logging.FileHandler)
    )
    monkeypatch.setattr(plugin.iface, "mainWindow", Mock(side_effect=RuntimeError("GUI failed")))
    with pytest.raises(RuntimeError, match="GUI failed"):
        plugin.initGui()
    assert logger.handlers == [external]
    assert owned.stream is None
