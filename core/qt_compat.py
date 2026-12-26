# -*- coding: utf-8 -*-
"""QGIS 3 (PyQt5) and QGIS 4 (PyQt6) compatibility helpers."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QDialog, QMessageBox
from qgis.core import Qgis, QgsMapLayerProxyModel, QgsWkbTypes


def line_geometry_type():
    """Return the Line geometry type enum compatible with QGIS 3 and 4."""
    if hasattr(Qgis, 'GeometryType'):
        return Qgis.GeometryType.Line
    return QgsWkbTypes.LineGeometry


def point_geometry_type():
    """Return the Point geometry type enum compatible with QGIS 3 and 4."""
    if hasattr(Qgis, 'GeometryType'):
        return Qgis.GeometryType.Point
    return QgsWkbTypes.PointGeometry


def message_level(name):
    """Return a Qgis message level enum ('Info', 'Warning', 'Critical', 'Success')."""
    enum_cls = getattr(Qgis, 'MessageLevel', Qgis)
    return getattr(enum_cls, name)


def map_layer_filter_line():
    """Return the LineLayer filter flag for QgsMapLayerProxyModel."""
    if hasattr(QgsMapLayerProxyModel, 'Filter'):
        return QgsMapLayerProxyModel.Filter.LineLayer
    return QgsMapLayerProxyModel.LineLayer


def map_layer_filter_point():
    """Return the PointLayer filter flag for QgsMapLayerProxyModel."""
    if hasattr(QgsMapLayerProxyModel, 'Filter'):
        return QgsMapLayerProxyModel.Filter.PointLayer
    return QgsMapLayerProxyModel.PointLayer


def dock_area_left():
    """Return LeftDockWidgetArea enum value across Qt5/Qt6."""
    if hasattr(Qt, 'DockWidgetArea'):
        return Qt.DockWidgetArea.LeftDockWidgetArea
    return Qt.LeftDockWidgetArea


def dock_areas_all():
    """Return AllDockWidgetAreas enum value across Qt5/Qt6."""
    if hasattr(Qt, 'DockWidgetArea'):
        return Qt.DockWidgetArea.AllDockWidgetAreas
    return Qt.AllDockWidgetAreas


def align_center():
    """Return AlignCenter enum across Qt5/Qt6."""
    if hasattr(Qt, 'AlignmentFlag'):
        return Qt.AlignmentFlag.AlignCenter
    return Qt.AlignCenter


def align_left():
    """Return AlignLeft enum across Qt5/Qt6."""
    if hasattr(Qt, 'AlignmentFlag'):
        return Qt.AlignmentFlag.AlignLeft
    return Qt.AlignLeft


def antialiasing_hint():
    """Return QPainter.RenderHint.Antialiasing across Qt5/Qt6."""
    from qgis.PyQt.QtGui import QPainter
    if hasattr(QPainter, 'RenderHint'):
        return QPainter.RenderHint.Antialiasing
    return QPainter.Antialiasing


def pen_style(name):
    """Return Qt.PenStyle.<name> across Qt5/Qt6."""
    enum_cls = getattr(Qt, 'PenStyle', Qt)
    return getattr(enum_cls, name)


def brush_style(name):
    """Return Qt.BrushStyle.<name> across Qt5/Qt6."""
    enum_cls = getattr(Qt, 'BrushStyle', Qt)
    return getattr(enum_cls, name)


def dialog_accepted():
    """Return QDialog Accepted code across Qt5/Qt6."""
    if hasattr(QDialog, 'DialogCode'):
        return QDialog.DialogCode.Accepted
    return QDialog.Accepted


def msgbox_buttons_yes_no():
    """Return Yes | No standard buttons across Qt5/Qt6."""
    if hasattr(QMessageBox, 'StandardButton'):
        return QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    return QMessageBox.Yes | QMessageBox.No


def msgbox_yes():
    """Return QMessageBox Yes button across Qt5/Qt6."""
    if hasattr(QMessageBox, 'StandardButton'):
        return QMessageBox.StandardButton.Yes
    return QMessageBox.Yes


def exec_widget(widget):
    """Execute a QDialog or QMessageBox across PyQt5 and PyQt6."""
    if hasattr(widget, 'exec'):
        return widget.exec()
    return widget.exec_()
