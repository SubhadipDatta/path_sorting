# -*- coding: utf-8 -*-
"""QGIS Processing provider for Path Sorting."""

import os

from qgis.PyQt.QtGui import QIcon
from qgis.core import QgsProcessingProvider

from .sort_algorithm import PathSortingAlgorithm


class PathSortingProvider(QgsProcessingProvider):
    """Registers Path Sorting algorithms in the QGIS Processing Toolbox."""

    def id(self):
        return 'path_sorting'

    def name(self):
        return 'Path Sorting'

    def icon(self):
        icon_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), 'icon.png'
        )
        return QIcon(icon_path)

    def loadAlgorithms(self):
        self.addAlgorithm(PathSortingAlgorithm())
