# -----------------------------------------------------------
#
# TEKSI Wastewater
#
# Copyright (C) 2012  Matthias Kuhn
# -----------------------------------------------------------
#
# licensed under the terms of GNU GPL 2
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License along
# with this progsram; if not, write to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# ---------------------------------------------------------------------


import logging
import os
import shutil

from qgis.core import Qgis, QgsApplication, QgsProject
from qgis.PyQt.QtCore import QLocale, QSettings, Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QApplication, QMessageBox, QToolBar
from qgis.utils import qgsfunction

from .gui.twwelevationprofilewidget import TwwElevationProfileWidget
from .gui.twwprofiledockwidget import TwwProfileDockWidget
from .gui.twwselectionextenderwidget import TwwSelectionExtenderWidget
from .gui.twwsettingsdialog import TwwSettingsDialog
from .gui.twwwizard import TwwWizard
from .interlis.utils.modelbaker.iliwrapper.ili2dbutils import JavaNotFoundError
from .processing_provider.provider import TwwProcessingProvider
from .tools.twwmaptools import (
    TwwMapToolConnectNetworkElements,
    TwwProfileMapTool,
    TwwTreeMapTool,
)
from .tools.twwnetwork import TwwGraphManager
from .tools.twwselectionextender import TwwSelectionExtender
from .utils.database_utils import DatabaseUtils
from .utils.issues import Issue, IssueLevel
from .utils.plugin_utils import plugin_root_path
from .utils.qt_utils import OverrideCursor
from .utils.translation import setup_i18n
from .utils.twwlayermanager import TwwLayerManager
from .utils.twwlogging import TwwQgsLogHandler

LOGFORMAT = "%(asctime)s:%(levelname)s:%(module)s:%(message)s"

REQUIRED_LAYERS = {
    "vw_network_node",
    "vw_network_segment",
    "vw_tww_wastewater_structure",
}


@qgsfunction(0, "System")
def locale(values, feature, parent):
    return QSettings().value("locale/userLocale", QLocale.system().name())


class TeksiWastewaterPlugin:
    """
    A plugin for wastewater management
    https://github.com/teksi/wastewater
    """

    # The networkAnalyzer will manage the networklayers and pathfinding
    network_analyzer = None

    # Remember not to reopen the dock if there's already one opened
    profile_dock = None

    # Wizard
    wizarddock = None

    def __init__(self, iface):
        if os.environ.get("QGIS_DEBUGPY_HAS_LOADED") is None and QSettings().value(
            "/TWW/DeveloperMode", False, type=bool
        ):
            try:
                import debugpy

                debugpy.configure(python=shutil.which("python"))
                debugpy.listen(("localhost", 5678))
            except Exception as e:
                print(f"Unable to create debugpy debugger: {e}")
            else:
                os.environ["QGIS_DEBUGPY_HAS_LOADED"] = "1"

        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.nodes = None
        self.edges = None
        self.plotWidget = None
        self._tww_available = False

        self.interlisImporterExporter = None

        self.initLogger()
        setup_i18n()

    def tr(self, source_text):
        """
        This does not inherit from QObject but for the translation to work (in particular to have translatable strings
        picked up) we need a tr method.
        :rtype : unicode
        :param source_text: The text to translate
        :return: The translated text
        """
        return QApplication.translate("TeksiWastewaterPlugin", source_text)

    def initLogger(self):
        """
        Initializes the logger
        """
        self.logger = logging.getLogger(__package__)

        settings = QSettings()

        loglevel = settings.value("/TWW/LogLevel", "Warning")
        logfile = settings.value("/TWW/LogFile", None)

        if hasattr(self.logger, "twwFileHandler"):
            self.logger.removeHandler(self.logger.twwFileHandler)
            del self.logger.twwFileHandler

        current_handlers = [h.__class__.__name__ for h in self.logger.handlers]
        if self.__class__.__name__ not in current_handlers:
            self.logger.addHandler(TwwQgsLogHandler())

        if logfile:
            log_handler = logging.FileHandler(logfile)
            fmt = logging.Formatter(LOGFORMAT)
            log_handler.setFormatter(fmt)
            self.logger.addHandler(log_handler)
            self.logger.fileHandler = log_handler

        if "Debug" == loglevel:
            self.logger.setLevel(logging.DEBUG)
        elif "Info" == loglevel:
            self.logger.setLevel(logging.INFO)
        elif "Warning" == loglevel:
            self.logger.setLevel(logging.WARNING)
        elif "Error" == loglevel:
            self.logger.setLevel(logging.ERROR)

        fp = os.path.join(os.path.abspath(os.path.dirname(__file__)), "metadata.txt")

        ini_text = QSettings(fp, QSettings.Format.IniFormat)
        verno = ini_text.value("version")

        self.logger.info("TEKSI Wastewater plugin version " + verno + " started")

    def initGui(self):
        """
        Called to setup the plugin GUI
        """

        self.toolbarButtons = []

        # Create toolbar button
        self.profileAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/wastewater-profile.svg")),
            self.tr("Profile"),
            self.iface.mainWindow(),
        )
        self.profileAction.setWhatsThis(self.tr("Reach trace"))
        self.profileAction.setEnabled(False)
        self.profileAction.setCheckable(True)
        self.profileAction.triggered.connect(self.profileToolClicked)

        self.downstreamAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/wastewater-downstream.svg")),
            self.tr("Downstream"),
            self.iface.mainWindow(),
        )
        self.downstreamAction.setWhatsThis(self.tr("Downstream reaches"))
        self.downstreamAction.setEnabled(False)
        self.downstreamAction.setCheckable(True)
        self.downstreamAction.triggered.connect(self.downstreamToolClicked)

        self.upstreamAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/wastewater-upstream.svg")),
            self.tr("Upstream"),
            self.iface.mainWindow(),
        )
        self.upstreamAction.setWhatsThis(self.tr("Upstream reaches"))
        self.upstreamAction.setEnabled(False)
        self.upstreamAction.setCheckable(True)
        self.upstreamAction.triggered.connect(self.upstreamToolClicked)

        self.wizardAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/wizard.svg")),
            self.tr("Wizard"),
            self.iface.mainWindow(),
        )
        self.wizardAction.setWhatsThis(self.tr("Create new manholes and reaches"))
        self.wizardAction.setEnabled(False)
        self.wizardAction.setCheckable(True)
        self.wizardAction.triggered.connect(self.wizard)

        self.connectNetworkElementsAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/link-wastewater-networkelement.svg")),
            self.tr("Connect wastewater networkelements"),
            self.iface.mainWindow(),
        )
        self.connectNetworkElementsAction.setEnabled(False)
        self.connectNetworkElementsAction.setCheckable(True)
        self.connectNetworkElementsAction.triggered.connect(self.connectNetworkElements)

        self.refreshNetworkTopologyAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/refresh-network.svg")),
            self.tr("Refresh network topology"),
            self.iface.mainWindow(),
        )
        self.refreshNetworkTopologyAction.setWhatsThis(self.tr("Refresh network topology"))
        self.refreshNetworkTopologyAction.setEnabled(False)
        self.refreshNetworkTopologyAction.setCheckable(False)
        self.refreshNetworkTopologyAction.triggered.connect(
            self.refreshNetworkTopologyActionClicked
        )

        self.updateSymbologyAction = QAction(self.tr("Update symbology"), self.iface.mainWindow())
        self.updateSymbologyAction.triggered.connect(self.updateSymbology)

        self.validityCheckAction = QAction(self.tr("Validity check"), self.iface.mainWindow())
        self.validityCheckAction.triggered.connect(self.tww_validity_check_action)

        self.enableSymbologyTriggersAction = QAction(
            self.tr("Enable symbology triggers"), self.iface.mainWindow()
        )
        self.enableSymbologyTriggersAction.triggered.connect(self.enable_symbology_triggers)

        self.disableSymbologyTriggersAction = QAction(
            self.tr("Disable symbology triggers"), self.iface.mainWindow()
        )
        self.disableSymbologyTriggersAction.triggered.connect(self.disable_symbology_triggers)

        self.refreshmaterializedViewsAction = QAction(
            self.tr("Refresh materialized views"), self.iface.mainWindow()
        )
        self.refreshmaterializedViewsAction.triggered.connect(self.refresh_materialized_views)

        self.settingsAction = QAction(
            QIcon(QgsApplication.getThemeIcon("/mActionOptions.svg")),
            self.tr("Settings"),
            self.iface.mainWindow(),
        )
        self.settingsAction.triggered.connect(self.showSettings)

        self.aboutAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/teksi-abwasser-logo.svg")),
            self.tr("About"),
            self.iface.mainWindow(),
        )
        self.aboutAction.triggered.connect(self.about)

        self.importAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/interlis_import.svg")),
            self.tr("Import from interlis"),
            self.iface.mainWindow(),
        )
        self.importAction.setWhatsThis(self.tr("Import from INTERLIS"))
        self.importAction.setEnabled(False)
        self.importAction.setCheckable(False)
        self.importAction.triggered.connect(self.actionImportClicked)

        self.exportAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/interlis_export.svg")),
            self.tr("Export to interlis"),
            self.iface.mainWindow(),
        )
        self.exportAction.setWhatsThis(self.tr("Export to INTERLIS"))
        self.exportAction.setEnabled(False)
        self.exportAction.setCheckable(False)
        self.exportAction.triggered.connect(self.actionExportClicked)

        # Add toolbar button and menu item
        self.toolbar = QToolBar(self.tr("TEKSI Wastewater Toolbar"))
        self.toolbar.setObjectName(self.toolbar.windowTitle())
        self.toolbar.setWhatsThis(self.tr("TEKSI Wastewater Toolbar"))
        self.toolbar.setToolTip(self.tr("TEKSI Wastewater Toolbar"))

        self.toolbar.addAction(self.profileAction)
        self.toolbar.addAction(self.upstreamAction)
        self.toolbar.addAction(self.downstreamAction)
        self.toolbar.addAction(self.wizardAction)
        self.toolbar.addAction(self.refreshNetworkTopologyAction)
        self.toolbar.addAction(self.connectNetworkElementsAction)

        self.main_menu_name = "TEKSI &Wastewater"
        self.iface.addPluginToMenu(self.main_menu_name, self.profileAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.updateSymbologyAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.validityCheckAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.enableSymbologyTriggersAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.disableSymbologyTriggersAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.refreshmaterializedViewsAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.settingsAction)
        self.iface.addPluginToMenu(self.main_menu_name, self.aboutAction)

        self._get_main_menu_action().setIcon(
            QIcon(os.path.join(plugin_root_path(), "icons/teksi-abwasser-logo.svg")),
        )

        self.update_admin_mode()

        self.iface.addToolBar(self.toolbar)

        # Local array of buttons to enable / disable based on context
        self.toolbarButtons.append(self.profileAction)
        self.toolbarButtons.append(self.upstreamAction)
        self.toolbarButtons.append(self.downstreamAction)
        self.toolbarButtons.append(self.wizardAction)
        self.toolbarButtons.append(self.refreshNetworkTopologyAction)
        self.toolbarButtons.append(self.importAction)
        self.toolbarButtons.append(self.exportAction)

        # plugin activation
        project = QgsProject.instance()
        project.layersAdded.connect(self._on_layers_added)
        project.readProject.connect(self._check_tww_layers)
        project.cleared.connect(self._on_project_cleared)
        self._tww_available = False

        # Init the object maintaining the network
        self.network_analyzer = TwwGraphManager()
        self.network_analyzer.message_emitted.connect(self.iface.messageBar().pushMessage)
        # Create the map tool for profile selection
        self.profile_tool = TwwProfileMapTool(
            self.iface, self.profileAction, self.network_analyzer
        )
        self.profile_tool.profileChanged.connect(self.onProfileChanged)

        self.upstream_tree_tool = TwwTreeMapTool(
            self.iface, self.upstreamAction, self.network_analyzer
        )
        self.upstream_tree_tool.setDirection("upstream")
        self.upstream_tree_tool.treeChanged.connect(self.onTreeChanged)
        self.downstream_tree_tool = TwwTreeMapTool(
            self.iface, self.downstreamAction, self.network_analyzer
        )
        self.downstream_tree_tool.setDirection("downstream")
        self.downstream_tree_tool.treeChanged.connect(self.onTreeChanged)

        self.maptool_connect_networkelements = TwwMapToolConnectNetworkElements(
            self.iface, self.connectNetworkElementsAction
        )

        self.processing_provider = TwwProcessingProvider()
        QgsApplication.processingRegistry().addProvider(self.processing_provider)

        # Handle the case where a project is already open when the plugin loads
        self._check_tww_layers()

        self.selectionExtenderWidget = None
        self.selectionExtenderAction = QAction(
            QIcon(os.path.join(plugin_root_path(), "icons/selection-extender.svg")),
            self.tr("Extend selection"),
            self.iface.mainWindow(),
        )
        self.selectionExtenderAction.setEnabled(False)
        self.selectionExtenderAction.setCheckable(True)
        self.selectionExtenderAction.toggled.connect(self.toggleSelectionExtenderWidget)

        self.toolbar.addAction(self.selectionExtenderAction)
        self.toolbarButtons.append(self.selectionExtenderAction)
        self.selectionExtenderController = TwwSelectionExtender(self.iface)

    def _on_layers_added(self, layers):
        if self._tww_available:
            return

        if any(
            any(layer.id().startswith(prefix) for prefix in REQUIRED_LAYERS) for layer in layers
        ):
            self._check_tww_layers()

    def _get_validity_issues(self, include_ili: bool = False) -> list[Issue]:
        try:
            return DatabaseUtils.get_validity_check_issues(
                include_ili=include_ili, logger=self.logger
            )
        except Exception as exception:
            return [
                Issue(
                    self.tr(f"Could not check database validity: {exception}"),
                    IssueLevel.ERROR,
                )
            ]

    def tww_validity_check_startup(self):
        try:
            messages = []
            wastewater_node = TwwLayerManager.layer("vw_tww_wastewater_node")
            if not wastewater_node:
                wastewater_node = TwwLayerManager.layer("vw_wastewater_node")
                if wastewater_node:
                    messages.append(
                        Issue(
                            self.tr(
                                "Project uses tww_app.vw_wastewater_node instead of "
                                "tww_app.vw_tww_wastewater_node. This will make plugin functionalities fail."
                            ),
                            IssueLevel.ERROR,
                        )
                    )
                else:
                    messages.append(
                        Issue(
                            self.tr(
                                "Project does not load tww_app.vw_tww_wastewater_node. "
                                "This will make plugin functionalities fail."
                            ),
                            IssueLevel.ERROR,
                        )
                    )

        except Exception as exception:
            return [
                Issue(
                    self.tr(f"Could not check database validity: {exception}"),
                    IssueLevel.ERROR,
                )
            ]
        issues = self._get_validity_issues(include_ili=False)

        for issue in issues:
            self.iface.messageBar().pushMessage(
                issue.level.name.title(),
                issue.message,
                level=self._qgis_issue_level(issue.level),
            )

    def tww_validity_check_action(self):
        issues = self._get_validity_issues(include_ili=True)
        errors = [i for i in issues if i.level == IssueLevel.ERROR]

        if not errors:
            QMessageBox.information(
                self.iface.mainWindow(),
                self.validityCheckAction.text(),
                self.tr("There are no database validity issues."),
            )
        else:
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.validityCheckAction.text(),
                self.tr("Database has validity issues: see logs for details"),
            )

    def enable_symbology_triggers(self):

        # Check that layers are not in edit mode
        if self._check_layers_in_edit_mode():
            self.iface.messageBar().pushMessage(
                "Error",
                "Cannot enable Symbology Triggers while layers are in edit mode. Please save or discard your edits first.",
                level=Qgis.Critical,
            )
            return

        try:
            DatabaseUtils.enable_symbology_triggers()
            QMessageBox.information(
                self.iface.mainWindow(),
                self.enableSymbologyTriggersAction.text(),
                self.tr("Symbology triggers have been successfully enabled"),
            )

        except Exception as exception:
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.enableSymbologyTriggersAction.text(),
                self.tr(f"Symbology triggers cannot be enabled:\n\n{exception}"),
            )

    def disable_symbology_triggers(self):

        # Check that layers are not in edit mode
        if self._check_layers_in_edit_mode():
            self.iface.messageBar().pushMessage(
                "Error",
                "Cannot disable Symbology Triggers while layers are in edit mode. Please save or discard your edits first.",
                level=Qgis.Critical,
            )
            return

        try:
            DatabaseUtils.disable_symbology_triggers()
            QMessageBox.information(
                self.iface.mainWindow(),
                self.disableSymbologyTriggersAction.text(),
                self.tr("Symbology triggers have been successfully disabled"),
            )

        except Exception as exception:
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.disableSymbologyTriggersAction.text(),
                self.tr(f"Symbology triggers cannot be disabled:\n\n{exception}"),
            )

    def refresh_materialized_views(self):
        # Check that layers are not in edit mode
        if self._check_layers_in_edit_mode():
            self.iface.messageBar().pushMessage(
                "Error",
                "Cannot disable Symbology Triggers while layers are in edit mode. Please save or discard your edits first.",
                level=Qgis.Critical,
            )
            return

        try:
            DatabaseUtils.refresh_matviews()
            QMessageBox.information(
                self.iface.mainWindow(),
                self.refreshmaterializedViewsAction.text(),
                self.tr("Materialized views have been successfully refreshed"),
            )

        except Exception as exception:
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.refreshmaterializedViewsAction.text(),
                self.tr(f"Materialized views cannot be refreshed:\n\n{exception}"),
            )

    def unload(self):
        """
        Called when unloading
        """
        self.toolbar.removeAction(self.profileAction)
        self.toolbar.removeAction(self.upstreamAction)
        self.toolbar.removeAction(self.downstreamAction)
        self.toolbar.removeAction(self.wizardAction)
        self.toolbar.removeAction(self.refreshNetworkTopologyAction)
        self.toolbar.removeAction(self.connectNetworkElementsAction)
        self.toolbar.removeAction(self.selectionExtenderAction)

        if self.importAction in self.toolbar.actions():
            self.toolbar.removeAction(self.importAction)
        if self.exportAction in self.toolbar.actions():
            self.toolbar.removeAction(self.exportAction)

        # Detach the toolbar from the main window before the deferred delete:
        # Plugin Reloader re-adds a toolbar with the same objectName within the
        # same event-loop turn, and a still-parented old one makes QGIS warn
        # about "duplicated widget(s) not cleaned up ... during unload".
        self.iface.mainWindow().removeToolBar(self.toolbar)
        self.toolbar.setParent(None)
        self.toolbar.deleteLater()

        self.iface.removePluginMenu(self.main_menu_name, self.profileAction)
        self.iface.removePluginMenu(self.main_menu_name, self.updateSymbologyAction)
        self.iface.removePluginMenu(self.main_menu_name, self.validityCheckAction)
        self.iface.removePluginMenu(self.main_menu_name, self.settingsAction)
        self.iface.removePluginMenu(self.main_menu_name, self.aboutAction)
        self.iface.removePluginMenu(self.main_menu_name, self.enableSymbologyTriggersAction)
        self.iface.removePluginMenu(self.main_menu_name, self.disableSymbologyTriggersAction)
        self.iface.removePluginMenu(self.main_menu_name, self.refreshmaterializedViewsAction)

        QgsApplication.processingRegistry().removeProvider(self.processing_provider)

        if self.selectionExtenderWidget is not None:
            self.iface.removeDockWidget(self.selectionExtenderWidget)
            self.selectionExtenderWidget.deleteLater()
            self.selectionExtenderWidget = None

        # The profile and wizard docks are created lazily and stay parented to
        # the main window; without this a reload leaves the old dock behind
        # next to the one the new plugin instance creates.
        if self.profile_dock is not None:
            dock = self.profile_dock
            self.iface.removeDockWidget(dock)
            # close() runs the regular teardown (onDockClosed restores the map
            # tool and clears our references) and WA_DeleteOnClose deletes it.
            dock.close()
            self.profile_dock = None

        if self.wizarddock is not None:
            self.iface.removeDockWidget(self.wizarddock)
            self.wizarddock.setParent(None)
            self.wizarddock.deleteLater()
            self.wizarddock = None

    def _on_project_cleared(self):
        self._on_tww_project_unavailable()

    def _check_tww_layers(self):
        """
        Checks whether a TWW project is available (i.e. some required TWW layers are present in the current project).
        If so, enables the plugin.
        """
        all_layer_ids = list(QgsProject.instance().mapLayers().keys())

        for tww_id in REQUIRED_LAYERS:
            if not any(lyr_id.startswith(tww_id) for lyr_id in all_layer_ids):
                return

        self._on_tww_project_available()

    def _check_layers_in_edit_mode(self):
        # Check that layers are not in edit mode
        if (
            TwwLayerManager.layer("vw_network_segment").isEditable()
            or TwwLayerManager.layer("vw_network_node").isEditable()
        ):
            return True

        return False

    def _on_tww_project_available(self):
        self._tww_available = True
        network_segment = TwwLayerManager.layer("vw_network_segment")
        network_node = TwwLayerManager.layer("vw_network_node")

        self.connectNetworkElementsAction.setEnabled(True)
        self.network_analyzer.setLayers(network_segment, network_node)

        for b in self.toolbarButtons:
            b.setEnabled(True)

        self._configure_database_connection_config_from_tww_layer()
        self.tww_validity_check_startup()

    def _on_tww_project_unavailable(self):
        self._tww_available = False
        self.connectNetworkElementsAction.setEnabled(False)
        self.network_analyzer.setLayers(None, None)

        for b in self.toolbarButtons:
            b.setEnabled(False)

    def profileToolClicked(self):
        """
        Is executed when the profile button is clicked
        """
        if not self.profileAction.isChecked():
            # Button was unchecked — close the dock
            if self.profile_dock is not None:
                self.profile_dock.close()
            return

        self.openDock()
        # Set the profile map tool
        self.profile_tool.setActive()

    def upstreamToolClicked(self):
        """
        Is executed when the user clicks the upstream search tool
        """
        self.openDock()
        self.upstream_tree_tool.setActive()

    def downstreamToolClicked(self):
        """
        Is executed when the user clicks the downstream search tool
        """
        self.openDock()
        self.downstream_tree_tool.setActive()

    def refreshNetworkTopologyActionClicked(self):
        """
        Is executed when the user clicks the refreshNetworkTopologyAction tool
        """

        # Check that layers are not in edit mode
        if self._check_layers_in_edit_mode():
            self.iface.messageBar().pushMessage(
                "Error",
                "Cannot refresh network topology while layers are in edit mode. Please save or discard your edits first.",
                level=Qgis.Critical,
            )
            return

        self.network_analyzer.refresh()

    def wizard(self):
        """"""
        if not self.wizarddock:
            self.wizarddock = TwwWizard(self.iface.mainWindow(), self.iface)
        self.logger.debug("Opening Wizard")
        self.iface.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.wizarddock)
        self.wizarddock.show()

    def connectNetworkElements(self, checked):
        self.iface.mapCanvas().setMapTool(self.maptool_connect_networkelements)

    def openDock(self):
        """
        Opens the dock
        """
        if self.profile_dock is None:
            self.logger.debug("Open dock")
            self.profile_dock = TwwProfileDockWidget(
                self.iface.mainWindow(),
                self.iface.mapCanvas(),
                self.iface.addDockWidget,
            )
            self.profile_dock.closed.connect(self.onDockClosed)
            self.profile_dock.canvasCleared.connect(self.onDockCanvasCleared)
            self.profile_dock.showIt()

            self.plotWidget = TwwElevationProfileWidget(self.profile_dock)
            self.profile_dock.addPlotWidget(self.plotWidget)
            # Restore the last trace's state (enables "Select current path") but
            # do NOT redraw it: reopening the dock should start with an empty
            # canvas, not silently re-render the previous selection.
            self.profile_dock.setTree(self.nodes, self.edges, render=False)

    def onDockCanvasCleared(self):
        """
        Clear Canvas was clicked in the dock: reset the profile map tool too.
        Without this the tool keeps its path and segment history, and the
        "cleared" profile resurrects in full on the next map click.
        """
        tool = getattr(self, "profile_tool", None)
        if tool is not None and hasattr(tool, "clearAll"):
            tool.clearAll()

    def onDockClosed(self):  # used when Dock dialog is closed
        """
        Gets called when the dock is closed
        All the cleanup of the dock has to be done here
        """
        # Deactivate profile map tool and restore previous tool
        if hasattr(self, "profile_tool") and self.profile_tool:
            canvas = self.iface.mapCanvas()
            # Save extent before cleanup to prevent zoom caused by rubberBand.reset()
            saved_extent = canvas.extent()

            if self.profile_tool.saveTool:
                canvas.setMapTool(self.profile_tool.saveTool)
            else:
                canvas.unsetMapTool(self.profile_tool)

            # Restore the original extent to prevent unwanted zoom
            canvas.setExtent(saved_extent)

        # Clear elevation profile widget highlight
        if self.plotWidget and hasattr(self.plotWidget, "clearHighlight"):
            self.plotWidget.clearHighlight()

        self.profileAction.setChecked(False)
        self.profile_dock = None
        # Dock uses WA_DeleteOnClose, so the plot widget is destroyed with it
        self.plotWidget = None

    def onProfileChanged(self, profile):
        """
        The profile changed: update the plot
        @param profile: The profile to plot
        """
        if not self.plotWidget:
            return

        from qgis.core import QgsGeometry

        self.logger.debug(
            f"onProfileChanged: Received new profile with {len(profile.getElements())} elements"
        )

        # An empty profile is a deliberate clear (right-click, new path start,
        # undo of the last segment): clear the plot too, or the canvas keeps
        # showing a path the tool no longer holds.
        if not profile.getElements():
            if hasattr(self.plotWidget, "clearProfile"):
                self.plotWidget.clearProfile()
            return

        # Get geometry directly from profile_tool's pathPolyline
        # This is already in the correct order (built in appendProfile)
        path_polyline = getattr(self.profile_tool, "pathPolyline", None)
        # Selected-path features so the profile renders only this path, not the
        # side branches that merely share a node with it.
        reach_ids = getattr(self.profile_tool, "profile_reach_ids", None)
        node_points = getattr(self.profile_tool, "profile_node_points", None)
        if path_polyline:
            profile_geometry = QgsGeometry.fromPolylineXY(path_polyline)
            if profile_geometry and not profile_geometry.isEmpty():
                self.plotWidget.setProfileCurve(
                    profile_geometry, reach_ids=reach_ids, node_points=node_points
                )
            else:
                self.logger.warning("onProfileChanged: Geometry is empty or invalid")
        else:
            self.logger.warning(
                "onProfileChanged: pathPolyline is empty, building from profile elements"
            )
            self._buildProfileFromElements(profile)

    def _buildProfileFromElements(self, profile):
        """
        Fallback method to build profile geometry from profile elements.
        """
        from qgis.core import QgsGeometry

        reach_elements = [
            elem
            for elem in profile.getElements()
            if hasattr(elem, "type")
            and elem.type == "reach"
            and hasattr(elem, "detail_geometry")
            and elem.detail_geometry
        ]

        if not reach_elements:
            self.logger.warning("_buildProfileFromElements: No reach elements found in profile")
            return

        # Sort by start offset
        def get_start_offset(elem):
            if hasattr(elem, "reachPoints") and elem.reachPoints:
                offsets = [p.get("offset", 0) for p in elem.reachPoints.values() if "offset" in p]
                return min(offsets) if offsets else 0
            return 0

        reach_elements_sorted = sorted(reach_elements, key=get_start_offset)

        points = []
        for elem in reach_elements_sorted:
            if elem.detail_geometry:
                geom_points = elem.detail_geometry.asPolyline()
                if points and points[-1] == geom_points[0]:
                    points.extend(geom_points[1:])
                else:
                    points.extend(geom_points)

        if points:
            profile_geometry = QgsGeometry.fromPolylineXY(points)
            self.plotWidget.setProfileCurve(profile_geometry)
        else:
            self.logger.warning(
                "_buildProfileFromElements: No points extracted from reach elements"
            )

    def onTreeChanged(self, nodes, edges):
        if self.profile_dock:
            self.profile_dock.setTree(nodes, edges)
        self.nodes = nodes
        self.edges = edges

    def updateSymbology(self):
        try:
            with OverrideCursor(Qt.CursorShape.WaitCursor):
                DatabaseUtils.update_symbology()
            QMessageBox.information(
                self.iface.mainWindow(),
                self.updateSymbologyAction.text(),
                self.tr("Symbology has been successfully updated"),
            )

        except Exception as exception:
            QMessageBox.critical(
                self.iface.mainWindow(),
                self.updateSymbologyAction.text(),
                self.tr(f"Symbology update failed:\n\n{exception}"),
            )

    def showSettings(self):
        settings_dlg = TwwSettingsDialog(self.iface.mainWindow())
        settings_dlg.exec()

        self.update_admin_mode()

    def about(self):
        from .gui.about_dialog import AboutDialog

        AboutDialog(self.iface.mainWindow()).exec()

    def actionExportClicked(self):

        # Check that layers are not in edit mode
        if self._check_layers_in_edit_mode():
            self.iface.messageBar().pushMessage(
                "Error",
                "Cannot export data while layers are in edit mode. Please save or discard your edits first.",
                level=Qgis.Critical,
            )
            return

        if self.interlisImporterExporter is None:
            try:
                # We only import now to avoid useless exception if dependencies aren't met
                from .interlis.gui.interlis_importer_exporter_gui import (
                    InterlisImporterExporterGui,
                )

                self.interlisImporterExporter = InterlisImporterExporterGui()

            except ImportError as e:
                self.iface.messageBar().pushMessage(
                    "Error",
                    "Could not load Interlis exporter due to unmet dependencies.",
                    showMore=f"Error details:\n{str(e)}",
                    level=Qgis.Critical,
                )
                self.logger.error(str(e))
                return

            except JavaNotFoundError as e:
                self.iface.messageBar().pushMessage(
                    "Error",
                    "Could not load Interlis exporter due to missing Java.",
                    showMore=f"Error details:\n{str(e)}",
                    level=Qgis.Critical,
                )
                self.logger.error(str(e))
                return

        try:
            self.interlisImporterExporter.check_dependencies()
        except Exception as exception:
            self.iface.messageBar().pushMessage(
                "Error",
                f"Could not load start the Interlis exporter due to unmet dependencies: {exception}.",
                level=Qgis.Critical,
            )
            self.logger.error(str(exception))
            return

        self.interlisImporterExporter.action_export()

    def actionImportClicked(self):

        # Check that layers are not in edit mode
        if self._check_layers_in_edit_mode():
            self.iface.messageBar().pushMessage(
                "Error",
                "Cannot export data while layers are in edit mode. Please save or discard your edits first.",
                level=Qgis.Critical,
            )
            return

        if self.interlisImporterExporter is None:
            try:
                # We only import now to avoid useless exception if dependencies aren't met
                from .interlis.gui.interlis_importer_exporter_gui import (
                    InterlisImporterExporterGui,
                )

                self.interlisImporterExporter = InterlisImporterExporterGui()
            except ImportError as e:
                self.iface.messageBar().pushMessage(
                    "Error",
                    "Could not load Interlis importer due to unmet dependencies.",
                    showMore=f"Error details:\n{str(e)}",
                    level=Qgis.Critical,
                )
                self.logger.error(str(e))
                return

            except JavaNotFoundError as e:
                self.iface.messageBar().pushMessage(
                    "Error",
                    "Could not load Interlis importer due to missing Java.",
                    showMore=f"Error details:\n{str(e)}",
                    level=Qgis.Critical,
                )
                self.logger.error(str(e))
                return

        try:
            self.interlisImporterExporter.check_dependencies()
        except Exception as exception:
            self.iface.messageBar().pushMessage(
                "Error",
                f"Could not load start the Interlis importer due to unmet dependencies: {exception}.",
                level=Qgis.Critical,
            )
            self.logger.error(str(exception))
            return

        self.interlisImporterExporter.action_import()

    def _configure_database_connection_config_from_tww_layer(self) -> dict:
        """Configures tww2ili using the currently loaded TWW project layer"""

        pg_layer = TwwLayerManager.layer("vw_tww_wastewater_structure")
        if not pg_layer:
            self.iface.messageBar().pushMessage(
                "Error",
                "Could not determine the Postgres connection information. Make sure the TWW project is loaded.",
                level=Qgis.Critical,
            )

        self.logger.debug(
            f"dataprovider of vw_tww_wastewater_structure: {pg_layer.dataProvider().uri()}"
        )
        DatabaseUtils.databaseConfig.PGSERVICE = pg_layer.dataProvider().uri().service()
        DatabaseUtils.databaseConfig.PGHOST = pg_layer.dataProvider().uri().host()
        DatabaseUtils.databaseConfig.PGPORT = pg_layer.dataProvider().uri().port()
        DatabaseUtils.databaseConfig.PGDATABASE = pg_layer.dataProvider().uri().database()
        DatabaseUtils.databaseConfig.PGUSER = pg_layer.dataProvider().uri().username()
        DatabaseUtils.databaseConfig.PGPASS = pg_layer.dataProvider().uri().password()

    def _get_main_menu_action(self):
        actions = self.iface.pluginMenu().actions()
        result_actions = [action for action in actions if action.text() == self.main_menu_name]

        # OSX does not support & in the menu title
        if not result_actions:
            result_actions = [
                action
                for action in actions
                if action.text() == self.main_menu_name.replace("&", "")
            ]

        return result_actions[0]

    def update_admin_mode(self):

        admin_mode = QSettings().value("/TWW/AdminMode", False)
        # seems QGIS loads True as "true" on restart ?!
        if admin_mode and admin_mode != "false":
            admin_mode = True
            self.toolbar.addAction(self.refreshNetworkTopologyAction)
            self.toolbar.addAction(self.importAction)
            self.toolbar.addAction(self.exportAction)
        else:
            self.toolbar.removeAction(self.refreshNetworkTopologyAction)
            self.toolbar.removeAction(self.importAction)
            self.toolbar.removeAction(self.exportAction)
            admin_mode = False

        self.enableSymbologyTriggersAction.setEnabled(admin_mode)
        self.disableSymbologyTriggersAction.setEnabled(admin_mode)
        self.refreshmaterializedViewsAction.setEnabled(admin_mode)

    def toggleSelectionExtenderWidget(self, checked: bool):
        if checked:
            if self.selectionExtenderWidget is None:
                self.selectionExtenderWidget = TwwSelectionExtenderWidget(
                    self.iface,
                    self.iface.mainWindow(),
                )
                self.selectionExtenderWidget.setController(self.selectionExtenderController)

                self.iface.addDockWidget(
                    Qt.DockWidgetArea.RightDockWidgetArea, self.selectionExtenderWidget
                )

                self.selectionExtenderWidget.visibilityChanged.connect(
                    self._onSelectionExtenderVisibilityChanged
                )

            self.selectionExtenderWidget.show()
            self.selectionExtenderWidget.raise_()
            self.selectionExtenderWidget.activateWindow()

        else:
            if self.selectionExtenderWidget is not None:
                self.selectionExtenderWidget.hide()

    def _onSelectionExtenderVisibilityChanged(self, visible: bool):
        # escape from loop visibilityChanged <-> toggled
        self.selectionExtenderAction.blockSignals(True)
        self.selectionExtenderAction.setChecked(visible)
        self.selectionExtenderAction.blockSignals(False)

    def _qgis_issue_level(self, issue_level):
        if issue_level == IssueLevel.ERROR:
            return Qgis.Critical
        elif issue_level == IssueLevel.INFO:
            return Qgis.Info

        return Qgis.Warning
