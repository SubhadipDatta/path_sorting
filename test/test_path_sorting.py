# coding=utf-8
"""Plugin smoke tests for PathSorting."""

import configparser
import importlib
import os
import sys
import unittest

from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer

from .utilities import get_qgis_app

QGIS_APP, CANVAS, IFACE, PARENT = get_qgis_app()


class PathSortingPluginTest(unittest.TestCase):
    """Test plugin entry point, metadata, and baseline behavior."""

    def tearDown(self):
        QgsProject.instance().removeAllMapLayers()

    def _load_plugin_package(self):
        plugin_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
        parent_dir = os.path.dirname(plugin_dir)
        pkg_name = os.path.basename(plugin_dir)
        if parent_dir not in sys.path:
            sys.path.insert(0, parent_dir)
        return importlib.import_module(pkg_name)

    def test_class_factory_loads(self):
        """Test that classFactory initializes PathSorting cleanly."""
        pkg = self._load_plugin_package()
        plugin = pkg.classFactory(IFACE)
        self.assertIsNotNone(plugin)
        plugin.initGui()
        self.assertEqual(len(plugin.actions), 1)
        plugin.unload()

    def test_run_reverses_multiline_starting_at_point(self):
        """Test baseline v0.4 behavior: line starting at point gets reversed."""
        pkg = self._load_plugin_package()
        plugin = pkg.classFactory(IFACE)

        line_layer = QgsVectorLayer('MultiLineString?crs=EPSG:4326', 'lines', 'memory')
        pt_layer = QgsVectorLayer('Point?crs=EPSG:4326', 'points', 'memory')

        f_line = QgsFeature()
        f_line.setGeometry(
            QgsGeometry.fromMultiPolylineXY([[QgsPointXY(0, 0), QgsPointXY(10, 0)]])
        )
        line_layer.dataProvider().addFeatures([f_line])

        f_pt = QgsFeature()
        f_pt.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(0, 0)))
        pt_layer.dataProvider().addFeatures([f_pt])

        QgsProject.instance().addMapLayers([line_layer, pt_layer])
        plugin.run()

        updated_feat = next(line_layer.getFeatures())
        pts = updated_feat.geometry().asMultiPolyline()[0]
        self.assertEqual((pts[0].x(), pts[0].y()), (10.0, 0.0))
        self.assertEqual((pts[-1].x(), pts[-1].y()), (0.0, 0.0))

    def test_metadata_supports_qgis_3_and_4(self):
        """Test that metadata.txt declares QGIS 3 and QGIS 4 version bounds."""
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
