# coding=utf-8
"""Comprehensive unit tests for PathSorting plugin, UI panel, backup, and Processing."""

import configparser
import gc
import importlib
import os
import sys
import tempfile
import unittest

from qgis.core import (
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProcessingContext,
    QgsProcessingFeedback,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)

from .utilities import get_qgis_app

QGIS_APP, CANVAS, IFACE, PARENT = get_qgis_app()


def _load_plugin_pkg():
    plugin_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
    parent_dir = os.path.dirname(plugin_dir)
    pkg_name = os.path.basename(plugin_dir)
    if parent_dir not in sys.path:
        sys.path.insert(0, parent_dir)
    return importlib.import_module(pkg_name)


PKG = _load_plugin_pkg()
from path_sorting.core.direction_sorter import (  # noqa: E402
    DirectionMode,
    default_backup_file_path,
    inspect_backup_destination,
    restore_from_gpkg_backup,
    sort_line_directions,
    validate_points_against_line_endpoints,
)
from path_sorting.processing_provider.sort_algorithm import PathSortingAlgorithm  # noqa: E402
from path_sorting.ui.direction_visual import OptionVisualDiagram  # noqa: E402


class PathSortingPluginTest(unittest.TestCase):
    """Test plugin lifecycle, sorting modes, validation, backup/restore, and UI."""

    def setUp(self):
        QgsProject.instance().removeAllMapLayers()

    def tearDown(self):
        QgsProject.instance().removeAllMapLayers()

    def _make_line_layer(self, lines, wkb='LineString', name='lines'):
        vl = QgsVectorLayer(f'{wkb}?crs=EPSG:3857', name, 'memory')
        feats = []
        for coords in lines:
            f = QgsFeature()
            pts = [QgsPointXY(x, y) for x, y in coords]
            if wkb == 'MultiLineString':
                f.setGeometry(QgsGeometry.fromMultiPolylineXY([pts]))
            else:
                f.setGeometry(QgsGeometry.fromPolylineXY(pts))
            feats.append(f)
        vl.dataProvider().addFeatures(feats)
        vl.updateExtents()
        return vl

    def _make_point_layer(self, points, name='points'):
        vl = QgsVectorLayer('Point?crs=EPSG:3857', name, 'memory')
        feats = []
        for x, y in points:
            f = QgsFeature()
            f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
            feats.append(f)
        vl.dataProvider().addFeatures(feats)
        vl.updateExtents()
        return vl

    def test_plugin_lifecycle_and_dock_panel(self):
        plugin = PKG.classFactory(IFACE)
        plugin.initGui()
        self.assertEqual(len(plugin.actions), 1)
        self.assertIsNotNone(plugin.provider)
        self.assertIsNotNone(
            QgsApplication.processingRegistry().providerById('path_sorting')
        )

        plugin.toggle_panel(True)
        self.assertIsNotNone(plugin.dock)
        self.assertTrue(plugin.dock.isVisible())
        plugin.unload()
        self.assertIsNone(plugin.dock)
        self.assertIsNone(
            QgsApplication.processingRegistry().providerById('path_sorting')
        )

    def test_singlepart_and_multipart_towards_and_from_point(self):
        # Single-part lines: L1 starts at point (0,0)->(10,0); L2 ends at point (20,0)->(0,0)
        lines = self._make_line_layer([
            [(0, 0), (10, 0)],
            [(20, 0), (0, 0)],
        ])
        # Duplicate point at (0,0) to ensure no double-reversal
        pts = self._make_point_layer([(0, 0), (0, 0)])

        res = sort_line_directions(
            lines,
            pts,
            mode=DirectionMode.TOWARDS_POINT,
            create_backup=False,
        )
        self.assertEqual(res.error, '')
        self.assertEqual(res.reversed_lines, 1)
        self.assertEqual(res.already_aligned_lines, 1)
        self.assertTrue(lines.isEditable())

        geoms = [f.geometry().asPolyline() for f in lines.getFeatures()]
        self.assertEqual([(p.x(), p.y()) for p in geoms[0]], [(10.0, 0.0), (0.0, 0.0)])
        self.assertEqual([(p.x(), p.y()) for p in geoms[1]], [(20.0, 0.0), (0.0, 0.0)])

        # Undo restores original L1 direction
        lines.undoStack().undo()
        geoms_undo = [f.geometry().asPolyline() for f in lines.getFeatures()]
        self.assertEqual([(p.x(), p.y()) for p in geoms_undo[0]], [(0.0, 0.0), (10.0, 0.0)])

        # Redo re-applies reversal
        lines.undoStack().redo()
        geoms_redo = [f.geometry().asPolyline() for f in lines.getFeatures()]
        self.assertEqual([(p.x(), p.y()) for p in geoms_redo[0]], [(10.0, 0.0), (0.0, 0.0)])

        # Test MultiLineString in FROM_POINT mode
        mlines = self._make_line_layer([[(10, 0), (0, 0)]], wkb='MultiLineString')
        res2 = sort_line_directions(
            mlines, pts, mode=DirectionMode.FROM_POINT, create_backup=False
        )
        self.assertEqual(res2.reversed_lines, 1)
        mgeom = next(mlines.getFeatures()).geometry().asMultiPolyline()[0]
        self.assertEqual([(p.x(), p.y()) for p in mgeom], [(0.0, 0.0), (10.0, 0.0)])

    def test_validation_rejects_segment_middle_and_unconnected_points(self):
        # Line from (0,0) -> (5,0) -> (10,0)
        lines = self._make_line_layer([[(0, 0), (5, 0), (10, 0)]])
        # P1 at endpoint (0,0); P2 on intermediate vertex (5,0); P3 on segment (2.5,0); P4 unconnected (50,50)
        pts = self._make_point_layer([(0, 0), (5, 0), (2.5, 0), (50, 50)])

        val = validate_points_against_line_endpoints(lines, pts, tolerance=0.0)
        self.assertEqual(val.total_points, 4)
        self.assertEqual(len(val.matched_endpoint_point_ids), 1)
        self.assertEqual(len(val.segment_only_point_ids), 2)
        self.assertEqual(len(val.unconnected_point_ids), 1)
        self.assertTrue(val.has_warnings)

        # If only segment/middle point touches line, sorting ignores it completely
        seg_only_pts = self._make_point_layer([(5, 0), (2.5, 0)])
        res = sort_line_directions(
            lines, seg_only_pts, mode=DirectionMode.TOWARDS_POINT, create_backup=False
        )
        self.assertEqual(res.reversed_lines, 0)
        self.assertEqual(res.unmatched_lines, 1)

    def test_ambiguous_both_ends_and_tolerance_and_selected_only(self):
        lines = self._make_line_layer([
            [(0, 0), (10, 0)],    # fid 1: both ends touch points -> ambiguous
            [(20.05, 0), (30, 0)],  # fid 2: near point (20,0) within tol=0.1
            [(40, 0), (50, 0)],   # fid 3: starts at (40,0), unselected
        ])
        pts = self._make_point_layer([(0, 0), (10, 0), (20, 0), (40, 0)])

        val = validate_points_against_line_endpoints(lines, pts, tolerance=0.1)
        self.assertEqual(len(val.ambiguous_line_ids), 1)

        # Select only fid 1 and fid 2
        fids = [f.id() for f in lines.getFeatures()]
        lines.selectByIds([fids[0], fids[1]])

        res = sort_line_directions(
            lines,
            pts,
            mode=DirectionMode.TOWARDS_POINT,
            tolerance=0.1,
            selected_only=True,
            create_backup=False,
        )
        self.assertEqual(res.checked_lines, 2)
        self.assertEqual(res.ambiguous_skipped_lines, 1)
        self.assertEqual(res.reversed_lines, 1)

        feats = list(lines.getFeatures())
        # fid 3 (unselected) remained untouched
        f3_pts = [(p.x(), p.y()) for p in feats[2].geometry().asPolyline()]
        self.assertEqual(f3_pts, [(40.0, 0.0), (50.0, 0.0)])

    def test_connected_line_propagation(self):
        # Chain: P(0,0) -- L1(0->10) -- L2(20->10) -- L3(30->20)
        lines = self._make_line_layer([
            [(0, 0), (10, 0)],
            [(20, 0), (10, 0)],
            [(30, 0), (20, 0)],
        ])
        pts = self._make_point_layer([(0, 0)])

        res = sort_line_directions(
            lines,
            pts,
            mode=DirectionMode.FROM_POINT,
            propagate=True,
            create_backup=False,
        )
        self.assertEqual(res.direct_reversed_lines, 0)
        self.assertEqual(res.propagated_reversed_lines, 2)
        self.assertEqual(res.reversed_lines, 2)

        geoms = [[(p.x(), p.y()) for p in f.geometry().asPolyline()] for f in lines.getFeatures()]
        self.assertEqual(geoms[0], [(0.0, 0.0), (10.0, 0.0)])
        self.assertEqual(geoms[1], [(10.0, 0.0), (20.0, 0.0)])
        self.assertEqual(geoms[2], [(20.0, 0.0), (30.0, 0.0)])

    def test_backup_gpkg_creation_restore_and_autosave_guard(self):
        # Memory layer cannot write backup to source folder -> blocks when create_backup=True
        mem_lines = self._make_line_layer([[(0, 0), (10, 0)]], name='mem_lines')
        pts = self._make_point_layer([(0, 0)])

        status = inspect_backup_destination(mem_lines)
        self.assertFalse(status.writable)
        self.assertTrue(status.is_remote_or_memory)

        blocked = sort_line_directions(mem_lines, pts, create_backup=True)
        self.assertTrue(bool(blocked.error))

        # Dock widget must disable & uncheck auto_save_cb when backup is impossible
        plugin = PKG.classFactory(IFACE)
        QgsProject.instance().addMapLayers([mem_lines, pts])
        dock = plugin._ensure_dock()
        dock.line_layer_combo.setLayer(mem_lines)
        dock.point_layer_combo.setLayer(pts)
        self.assertFalse(dock.auto_save_cb.isEnabled())
        self.assertFalse(dock.auto_save_cb.isChecked())
        dock.restore_all_renderers()

        # Real GeoPackage on disk creates backup in same folder, saves when auto_save=True, and restores
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            gpkg_path = os.path.join(tmpdir, 'network.gpkg')
            opts = QgsVectorFileWriter.SaveVectorOptions()
            opts.driverName = 'GPKG'
            opts.layerName = 'network'
            QgsVectorFileWriter.writeAsVectorFormatV3(
                mem_lines, gpkg_path, QgsProject.instance().transformContext(), opts
            )
            disk_layer = QgsVectorLayer(f'{gpkg_path}|layername=network', 'network', 'ogr')
            self.assertTrue(disk_layer.isValid())

            res = sort_line_directions(
                disk_layer,
                pts,
                mode=DirectionMode.TOWARDS_POINT,
                create_backup=True,
                auto_save=True,
            )
            self.assertEqual(res.error, '')
            self.assertTrue(res.saved)
            self.assertTrue(os.path.isfile(res.backup_path))
            self.assertEqual(os.path.dirname(res.backup_path), tmpdir)

            # Verify saved reversed geometry
            saved_pts = [(p.x(), p.y()) for p in list(disk_layer.getFeatures())[0].geometry().asPolyline()]
            self.assertEqual(saved_pts, [(10.0, 0.0), (0.0, 0.0)])

            # Restore from backup GeoPackage
            restored_count, restore_err = restore_from_gpkg_backup(
                disk_layer, res.backup_path, auto_save=True
            )
            self.assertEqual(restore_err, '')
            self.assertEqual(restored_count, 1)
            restored_pts = [(p.x(), p.y()) for p in list(disk_layer.getFeatures())[0].geometry().asPolyline()]
            self.assertEqual(restored_pts, [(0.0, 0.0), (10.0, 0.0)])

            del disk_layer
            gc.collect()

    def test_direction_arrows_toggle_restores_renderer(self):
        lines = self._make_line_layer([[(0, 0), (10, 0)]])
        QgsProject.instance().addMapLayers([lines])
        orig_renderer_type = lines.renderer().type()

        plugin = PKG.classFactory(IFACE)
        dock = plugin._ensure_dock()
        dock.line_layer_combo.setLayer(lines)

        dock.arrows_cb.setChecked(True)
        self.assertEqual(lines.renderer().symbol().symbolLayerCount(), 3)
        arrow_sub = lines.renderer().symbol().symbolLayer(1).subSymbol().symbolLayer(0)
        self.assertEqual(arrow_sub.color().name(), '#d9480f')

        dock.arrows_cb.setChecked(False)
        self.assertEqual(lines.renderer().type(), orig_renderer_type)
        self.assertEqual(lines.renderer().symbol().symbolLayerCount(), 1)
        plugin.unload()

    def test_gcs_warning_and_autosave_enabled_on_local_layer(self):
        gcs_lines = QgsVectorLayer('LineString?crs=EPSG:4326', 'gcs_lines', 'memory')
        pts = self._make_point_layer([(0, 0)])
        local_gpkg_lines = QgsVectorLayer(
            r'C:\Users\subha\Documents\GitHub\path_sorting\sample_test_data\path_sorting_sample.gpkg|layername=network_lines',
            'network_lines',
            'ogr',
        )
        self.assertTrue(local_gpkg_lines.isValid())

        QgsProject.instance().addMapLayers([gcs_lines, local_gpkg_lines, pts])
        plugin = PKG.classFactory(IFACE)
        dock = plugin._ensure_dock()

        # GCS layer triggers degree/PCS warning
        dock.line_layer_combo.setLayer(gcs_lines)
        self.assertTrue(dock.crs_warning_label.isVisibleTo(dock) or not dock.crs_warning_label.isHidden())
        self.assertIn('GCS', dock.tol_unit_label.text())

        # Local GPKG layer hides GCS warning and enables Auto-save checkbox when Backup is ON
        dock.line_layer_combo.setLayer(local_gpkg_lines)
        self.assertTrue(dock.crs_warning_label.isHidden())
        self.assertTrue(dock.backup_cb.isChecked())
        self.assertTrue(dock.auto_save_cb.isEnabled())
        plugin.unload()

    def test_selected_points_only_and_help_and_backup_visibility(self):
        lines = self._make_line_layer([
            [(0, 0), (10, 0)],
            [(20, 0), (30, 0)],
        ])
        pts = self._make_point_layer([(0, 0), (20, 0)])
        pt_fids = [f.id() for f in pts.getFeatures()]
        pts.selectByIds([pt_fids[0]])  # Select only point at (0,0)

        res = sort_line_directions(
            lines,
            pts,
            mode=DirectionMode.TOWARDS_POINT,
            selected_points_only=True,
            create_backup=False,
        )
        self.assertEqual(res.reversed_lines, 1)
        geoms = [[(p.x(), p.y()) for p in f.geometry().asPolyline()] for f in lines.getFeatures()]
        self.assertEqual(geoms[0], [(10.0, 0.0), (0.0, 0.0)])
        self.assertEqual(geoms[1], [(20.0, 0.0), (30.0, 0.0)])

        # UI controls: Help toggle + backup off hides backup location widget + visuals render
        plugin = PKG.classFactory(IFACE)
        QgsProject.instance().addMapLayers([lines, pts])
        dock = plugin._ensure_dock()
        dock.show()
        self.assertFalse(dock.help_frame.isVisible())
        dock.help_btn.setChecked(True)
        self.assertTrue(dock.help_frame.isVisible())
        dock.help_btn.setChecked(False)
        self.assertFalse(dock.help_frame.isVisible())

        dock.backup_cb.setChecked(False)
        self.assertFalse(dock.backup_location_widget.isVisible())
        self.assertFalse(dock.auto_save_cb.isEnabled())

        self.assertEqual(default_backup_file_path(lines), 'lines_backup.gpkg')
        for kind in ('selected_only', 'tolerance', 'propagate', 'arrows', 'backup'):
            widget = OptionVisualDiagram(kind)
            widget.resize(124, 28)
            widget.grab()
        plugin.unload()

    def test_processing_algorithm(self):
        lines = self._make_line_layer([[(0, 0), (10, 0)], [(20, 0), (0, 0)]])
        pts = self._make_point_layer([(0, 0)])
        alg = PathSortingAlgorithm()
        alg.initAlgorithm()
        context = QgsProcessingContext()
        feedback = QgsProcessingFeedback()
        out = alg.processAlgorithm(
            {
                alg.INPUT_LINES: lines,
                alg.INPUT_POINTS: pts,
                alg.DIRECTION_MODE: 0,  # Towards Point
                alg.TOLERANCE: 0.0,
                alg.PROPAGATE: False,
                alg.OUTPUT: 'memory:',
            },
            context,
            feedback,
        )
        out_layer = context.getMapLayer(out[alg.OUTPUT])
        self.assertIsNotNone(out_layer)
        geoms = [[(p.x(), p.y()) for p in f.geometry().asPolyline()] for f in out_layer.getFeatures()]
        self.assertEqual(geoms[0], [(10.0, 0.0), (0.0, 0.0)])
        self.assertEqual(geoms[1], [(20.0, 0.0), (0.0, 0.0)])

    def test_metadata_supports_qgis_3_and_4(self):
        meta_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), os.pardir, 'metadata.txt')
        )
        parser = configparser.ConfigParser()
        parser.optionxform = str
        parser.read(meta_path, encoding='utf-8')
        min_ver = parser.get('general', 'qgisMinimumVersion')
        max_ver = parser.get('general', 'qgisMaximumVersion')
        self.assertTrue(min_ver.startswith('3.'))
        self.assertGreaterEqual(float(max_ver.split('.')[0]), 4.0)


if __name__ == '__main__':
    unittest.main()
