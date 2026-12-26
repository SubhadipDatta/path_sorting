# coding=utf-8
"""Resources test.

.. note:: This program is free software; you can redistribute it and/or modify
     it under the terms of the GNU General Public License as published by
     the Free Software Foundation; either version 2 of the License, or
     (at your option) any later version.

"""

__author__ = 'mr.subhadip.work@gmail.com'
__date__ = '2026-09-06'
__copyright__ = 'Copyright 2026, Subhadip Datta, Rakesh Kr. Giri'

import unittest

from qgis.PyQt.QtGui import QIcon

import resources  # noqa: F401
from .utilities import get_qgis_app

QGIS_APP = get_qgis_app()


class PathSortingDialogTest(unittest.TestCase):
    """Test rerources work."""

    def setUp(self):
        """Runs before each test."""
        pass

    def tearDown(self):
        """Runs after each test."""
        pass

    def test_icon_png(self):
        """Test we can load icon resource."""
        path = ':/plugins/path_sorting/icon.png'
        icon = QIcon(path)
        self.assertFalse(icon.isNull())
        self.assertGreater(len(icon.availableSizes()), 0)

if __name__ == "__main__":
    suite = unittest.makeSuite(PathSortingDialogTest)
    runner = unittest.TextTestRunner(verbosity=2)
    runner.run(suite)



