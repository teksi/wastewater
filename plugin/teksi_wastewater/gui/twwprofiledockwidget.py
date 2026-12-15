# -----------------------------------------------------------
#
# Profile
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
# with this program; if not, print to the Free Software Foundation, Inc.,
# 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
#
# ---------------------------------------------------------------------


from qgis.core import QgsApplication, QgsFeatureRequest, QgsProject
from qgis.PyQt.QtCore import Qt, pyqtSignal, pyqtSlot
from qgis.PyQt.QtWidgets import (
    QAction,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QGridLayout,
    QMessageBox,
)

from ..utils.twwlayermanager import TwwLayerManager
from ..utils.ui import get_ui_class

DOCK_WIDGET_UI = get_ui_class("twwdockwidget.ui")


class TwwProfileDockWidget(QDockWidget, DOCK_WIDGET_UI):
    # Signal emitted when the widget is closed
    closed = pyqtSignal()
    # Emitted after Clear Canvas so the plugin can reset the profile map tool
    # too (its retained path would otherwise resurrect on the next map click).
    canvasCleared = pyqtSignal()
    canvas = None
    addDockWidget = None
    # Lookup table for vertical exaggeration values. Step 0 (0.5x) exists for
    # paths whose relief is too tall to fit at 1x (alpine networks): the fit
    # snap needs a sub-1 step or the first view of such a path is clipped.
    veLUT = {0: 0.5, 1: 1, 2: 2, 3: 3, 4: 5, 5: 10, 6: 20, 7: 30, 8: 50, 9: 100, 10: 500}

    def __init__(self, parent, canvas, add_dock_widget):
        QDockWidget.__init__(self, parent)
        self.setupUi(self)

        self.selectCurrentPathAction = QAction(self.tr("Select current path"), self.selectButton)
        self.selectCurrentPathAction.triggered.connect(self.onSelectCurrentPathAction)
        self.selectButton.setDefaultAction(self.selectCurrentPathAction)
        self.configureSelectionAction = QAction(self.tr("Configure Select"), self.selectButton)
        self.configureSelectionAction.triggered.connect(self.onConfigureSelectAction)
        self.selectButton.addAction(self.configureSelectionAction)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # Theme icon so the button matches the native elevation-profile dock
        # (and follows light/dark theme); the .ui cannot reference QGIS themes.
        self.zoomFullButton.setIcon(QgsApplication.getThemeIcon("mActionZoomFullExtent.svg"))
        self.canvas = canvas
        self.addDockWidget = add_dock_widget

        self.plotWidget = None

    def showIt(self):
        # self.setLocation( Qt.DockWidgetArea.BottomDockWidgetArea )
        self.location = Qt.DockWidgetArea.BottomDockWidgetArea
        minsize = self.minimumSize()
        maxsize = self.maximumSize()
        self.setMinimumSize(minsize)
        self.setMaximumSize(maxsize)
        self.canvas.setRenderFlag(False)

        self.addDockWidget(self.location, self)
        self.canvas.setRenderFlag(True)

        self.clearCanvasButton.clicked.connect(self.onClearCanvasClicked)
        self.printButton.clicked.connect(self.onPrintButtonClicked)
        self.exportImageButton.clicked.connect(self.onExportImageButtonClicked)
        self.performCalculationButton.clicked.connect(self.onPerformCalculationClicked)
        self.zoomFullButton.clicked.connect(self.onZoomFullClicked)

        self.mSliderVerticalExaggeration.valueChanged.connect(self.onVerticalExaggerationChanged)

    def closeEvent(self, event):
        self.closed.emit()
        return QDockWidget.closeEvent(self, event)

    def addPlotWidget(self, plot_widget):
        self.plotWidget = plot_widget
        self.verticalLayoutForPlot.addWidget(self.plotWidget)
        if hasattr(self.plotWidget, "fitExaggerationComputed"):
            self.plotWidget.fitExaggerationComputed.connect(self.onFitExaggerationComputed)
        # Take the startup label from the LUT rather than the .ui string, so the
        # two cannot drift apart, and seed the widget with the same value: the
        # profile is drawn at exactly the ratio the label claims. This value
        # only governs until the first path is selected, which snaps the slider
        # to that path's own scale (onFitExaggerationComputed).
        ve_val = self.veLUT[self.mSliderVerticalExaggeration.value()]
        self.mLblVerticalExaggeration.setText(str(ve_val) + "x")
        self.plotWidget.changeVerticalExaggeration(ve_val)

    @pyqtSlot(float)
    def onFitExaggerationComputed(self, fit_ve):
        """
        Snap the slider to the best step for the path that was just selected.

        The widget reports the ratio at which the whole path exactly fills the
        canvas; which discrete steps exist is the dock's business, so the
        snapping lives here. A single fixed default cannot serve every network
        — the readable exaggeration follows the slope, and slopes differ by an
        order of magnitude between a steep alpine network and a flat one.

        Snapping DOWN (the largest step that still fits) keeps the promise that
        a freshly selected path is first shown whole; snapping up would clip
        it. Setting the slider re-enters onVerticalExaggerationChanged, which
        relabels and re-applies — and when the step is already right nothing is
        emitted, leaving the widget to apply the value it already holds.
        """
        target = min(self.veLUT)
        for slider_value in sorted(self.veLUT):
            if self.veLUT[slider_value] <= fit_ve:
                target = slider_value
        if self.mSliderVerticalExaggeration.value() != target:
            self.mSliderVerticalExaggeration.setValue(target)

    @pyqtSlot(int)
    def onVerticalExaggerationChanged(self, value):
        ve_val = self.veLUT[value]
        self.mLblVerticalExaggeration.setText(str(ve_val) + "x")

        if self.plotWidget:
            self.plotWidget.changeVerticalExaggeration(ve_val)

    @pyqtSlot()
    def onClearCanvasClicked(self):
        """Clear the profile canvas and deselect features on map layers."""
        # Clear the profile widget (canvas, hover, manhole dashes)
        if self.plotWidget and hasattr(self.plotWidget, "clearProfile"):
            self.plotWidget.clearProfile()

        # Clear stored tree data
        self.nodes = None
        self.edges = None
        self.selectCurrentPathAction.setEnabled(False)
        self.performCalculationButton.setEnabled(False)

        # Deselect features on all related map layers
        for layer_name in [
            "vw_tww_reach",
            "vw_tww_wastewater_node",
            "vw_tww_wastewater_structure",
            "vw_tww_catchment_area",
        ]:
            layer = TwwLayerManager.layer(layer_name)
            if layer:
                layer.removeSelection()

        self.canvasCleared.emit()

    @pyqtSlot()
    def onPerformCalculationClicked(self):
        """
        Redraw the profile of the stored upstream/downstream trace.

        Reopening the dock restores the last trace WITHOUT rendering it (see
        setTree(render=False)); this button is the explicit way to draw it.
        """
        if getattr(self, "edges", None) is None:
            return
        if self.plotWidget and hasattr(self.plotWidget, "setProfileFromTree"):
            self.plotWidget.setProfileFromTree(self.edges)

    def _hasProfile(self):
        """True when the plot widget currently holds a profile curve."""
        if not self.plotWidget:
            return False
        has_profile = getattr(self.plotWidget, "hasProfile", None)
        return bool(has_profile()) if callable(has_profile) else True

    @pyqtSlot()
    def onZoomFullClicked(self):
        """
        Reset the view to the whole current path.

        Silent no-op without a profile: unlike Print/Export there is nothing
        the user might believe was produced, so no dialog is warranted.
        """
        if not self._hasProfile():
            return
        if self.plotWidget and hasattr(self.plotWidget, "zoomFullProfile"):
            self.plotWidget.zoomFullProfile()

    @pyqtSlot()
    def onPrintButtonClicked(self):
        if not self._hasProfile():
            QMessageBox.information(
                self,
                self.tr("Print function not available"),
                self.tr("Print function not available because of missing dependency QtWebKit"),
            )
            return

        self.plotWidget.printProfile()

    @pyqtSlot()
    def onExportImageButtonClicked(self):
        if not self._hasProfile():
            QMessageBox.information(
                self,
                self.tr("Export function not available"),
                self.tr("No profile is currently displayed."),
            )
            return

        self.plotWidget.exportProfileImage()

    @pyqtSlot()
    def onConfigureSelectAction(self):
        dlg = QDialog()
        dlg.setWindowTitle(self.tr("Selection Options"))
        dlg.setLayout(QGridLayout())

        ww_current_checkbox = QCheckBox(self.tr("Wastewater current"))
        status, _ = QgsProject.instance().readBoolEntry("Tww", "FollowWastewaterCurrent", True)
        ww_current_checkbox.setChecked(status)
        ww_planned_checkbox = QCheckBox(self.tr("Wastewater planned"))
        status, _ = QgsProject.instance().readBoolEntry("Tww", "FollowWastewaterPlanned", True)
        ww_planned_checkbox.setChecked(status)
        rw_current_checkbox = QCheckBox(self.tr("Rainwater current"))
        status, _ = QgsProject.instance().readBoolEntry("Tww", "FollowRainwaterCurrent", True)
        rw_current_checkbox.setChecked(status)
        rw_planned_checkbox = QCheckBox(self.tr("Rainwater planned"))
        status, _ = QgsProject.instance().readBoolEntry("Tww", "FollowRainwaterPlanned", True)
        rw_planned_checkbox.setChecked(status)
        btn_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        btn_box.accepted.connect(dlg.accept)
        btn_box.rejected.connect(dlg.reject)
        dlg.layout().addWidget(ww_current_checkbox)
        dlg.layout().addWidget(ww_planned_checkbox)
        dlg.layout().addWidget(rw_current_checkbox)
        dlg.layout().addWidget(rw_planned_checkbox)
        dlg.layout().addWidget(btn_box)

        if dlg.exec():
            QgsProject.instance().writeEntry(
                "Tww", "FollowWastewaterCurrent", ww_current_checkbox.isChecked()
            )
            QgsProject.instance().writeEntry(
                "Tww", "FollowWastewaterPlanned", ww_planned_checkbox.isChecked()
            )
            QgsProject.instance().writeEntry(
                "Tww", "FollowRainwaterCurrent", rw_current_checkbox.isChecked()
            )
            QgsProject.instance().writeEntry(
                "Tww", "FollowRainwaterPlanned", rw_planned_checkbox.isChecked()
            )

    @pyqtSlot()
    def onSelectCurrentPathAction(self):
        reaches = list()
        wastewater_nodes = list()
        wastewater_structures = list()

        for item in self.edges:
            item_information = item[2]
            if item_information["objType"] == "reach":
                reaches.append(item_information["baseFeature"])

        for item in self.nodes:
            if item["objType"] == "wastewater_node":
                wastewater_nodes.append(item["objId"])

        tww_wastewater_structures_layer = TwwLayerManager.layer("vw_tww_wastewater_structure")
        wastewater_nodes_layer = TwwLayerManager.layer("vw_tww_wastewater_node")
        tww_reach_layer = TwwLayerManager.layer("vw_tww_reach")
        catchment_areas_layer = TwwLayerManager.layer("vw_tww_catchment_area")

        wastewater_node_list = ",".join("'" + id + "'" for id in wastewater_nodes)
        reach_list = ",".join("'" + id + "'" for id in reaches)

        if catchment_areas_layer:
            request = QgsFeatureRequest()
            filters = list()
            if QgsProject.instance().readBoolEntry("Tww", "FollowWastewaterCurrent", True)[0]:
                filters.append(
                    f"fk_wastewater_networkelement_ww_current IN ({wastewater_node_list})"
                )
            if QgsProject.instance().readBoolEntry("Tww", "FollowWastewaterPlanned", True)[0]:
                filters.append(
                    f"fk_wastewater_networkelement_ww_planned IN ({wastewater_node_list})"
                )
            if QgsProject.instance().readBoolEntry("Tww", "FollowRainwaterCurrent", True)[0]:
                filters.append(
                    f"fk_wastewater_networkelement_rw_current IN ({wastewater_node_list})"
                )
            if QgsProject.instance().readBoolEntry("Tww", "FollowRainwaterPlanned", True)[0]:
                filters.append(
                    f"fk_wastewater_networkelement_rw_planned IN ({wastewater_node_list})"
                )

            if filters:
                request.setFilterExpression(" OR ".join(filters))
                features = catchment_areas_layer.getFeatures(request)
                catchment_areas_layer.select([f.id() for f in features])

        if tww_reach_layer:
            request = QgsFeatureRequest()
            request.setFilterExpression(f"obj_id IN ({reach_list})")
            features = tww_reach_layer.getFeatures(request)
            tww_reach_layer.select([f.id() for f in features])

        if wastewater_nodes_layer:
            request = QgsFeatureRequest()
            request.setFilterExpression(f"obj_id IN ({wastewater_node_list})")
            features = wastewater_nodes_layer.getFeatures(request)
            ids = list()
            for feature in features:
                ids.append(feature.id())
                wastewater_structures.append(feature["fk_wastewater_structure"])
            wastewater_nodes_layer.select(ids)

        wastewater_structure_list = ",".join(
            "'" + id + "'" for id in wastewater_structures if type(id) is str
        )

        if tww_wastewater_structures_layer:
            request = QgsFeatureRequest()
            request.setFilterExpression(f"obj_id IN ({wastewater_structure_list})")
            features = tww_wastewater_structures_layer.getFeatures(request)
            tww_wastewater_structures_layer.select([f.id() for f in features])

    def setTree(self, nodes, edges, render=True):
        self.nodes = nodes
        self.edges = edges
        self.selectCurrentPathAction.setEnabled(self.nodes is not None)
        self.performCalculationButton.setEnabled(self.nodes is not None)

        # Update profile widget if it supports setProfileFromTree.
        # render=False is used when merely restoring state on dock (re)open, so
        # a previous trace is not silently redrawn onto the fresh canvas.
        if render and self.plotWidget and hasattr(self.plotWidget, "setProfileFromTree"):
            self.plotWidget.setProfileFromTree(edges)
