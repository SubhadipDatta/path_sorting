# -*- coding: utf-8 -*-
"""Dockable bottom-left panel UI for Path Sorting."""

import os

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDockWidget,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from qgis.core import (
    Qgis,
    QgsLineSymbol,
    QgsMarkerLineSymbolLayer,
    QgsProject,
    QgsSimpleMarkerSymbolLayer,
    QgsSingleSymbolRenderer,
    QgsTemplatedLineSymbolLayerBase,
    QgsUnitTypes,
)
from qgis.gui import QgsMapLayerComboBox

from ..core.direction_sorter import (
    DirectionMode,
    default_backup_file_path,
    inspect_backup_destination,
    restore_from_gpkg_backup,
    sort_line_directions,
    validate_points_against_line_endpoints,
)
from ..core.qt_compat import (
    dock_areas_all,
    exec_widget,
    map_layer_filter_line,
    map_layer_filter_point,
    message_level,
    msgbox_buttons_yes_no,
    msgbox_yes,
)
from .direction_visual import DirectionOptionCard, OptionVisualDiagram


HELP_HTML = """
<b>How to Use Path Sorting</b>
<ol style="margin-left: -16px;">
  <li><b>Choose Line &amp; Point Layers:</b> Pick the line layer to orient and the reference point layer. Use <i>Selected line/point features only</i> to limit processing to selected features.</li>
  <li><b>Check Endpoint Warnings:</b> Only points touching line <i>start or end vertices</i> are used. Click <i>Select &amp; Zoom Unmatched</i> to highlight points that miss endpoints—either snap them to an endpoint, increase Tolerance, or run anyway to ignore them.</li>
  <li><b>Pick Line Direction:</b> Choose <i>Towards Point</i> (end vertex touches point) or <i>From Point</i> (start vertex touches point).</li>
  <li><b>Matching &amp; Preview:</b>
    <ul style="margin-left: -16px;">
      <li><i>Tolerance:</i> Distance in layer CRS units (use a Projected CRS / PCS in meters, not Geographic / degrees).</li>
      <li><i>Follow connected line chain:</i> When ON, lines connected end-to-end (even without a point on every junction) also align along the chain.</li>
      <li><i>Show direction arrows:</i> Temporarily draws filled orange arrowheads along lines so you can verify orientation before/after running.</li>
    </ul>
  </li>
  <li><b>Backup &amp; Edit Safety:</b> When Backup is ON, a GeoPackage (<code>.gpkg</code>) copy is saved before editing (defaults to the line layer's folder) and <i>Auto-save</i> can be enabled. When Backup is OFF, <i>Auto-save</i> stays disabled and the layer remains in Edit Mode so you can Undo/Redo or discard safely.</li>
</ol>
"""


class PathSortingDockWidget(QDockWidget):
    """Movable dockable panel for configuring and running Path Sorting."""

    def __init__(self, iface, parent=None):
        super().__init__('Path Sorting', parent)
        self.iface = iface
        self.setObjectName('PathSortingDockWidget')
        self.setAllowedAreas(dock_areas_all())

        self._custom_backup_path = None
        self._last_backup_path = ''
        self._last_backup_layer_id = ''
        self._last_validation = None
        self._saved_renderers = {}  # layer_id -> cloned QgsFeatureRenderer
        self._connected_edit_layer = None

        self._build_ui()
        self._connect_signals()
        self._refresh_all_states()

    def _build_ui(self):
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(getattr(QFrame, 'Shape', QFrame).NoFrame)

        container = QWidget(scroll)
        main_layout = QVBoxLayout(container)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(8)

        # Header row with Help toggle button
        header_row = QHBoxLayout()
        title_label = QLabel('<b>Path Sorting</b> — Line Direction Tool', container)
        header_row.addWidget(title_label)
        header_row.addStretch(1)
        self.help_btn = QPushButton('? Help', container)
        self.help_btn.setCheckable(True)
        self.help_btn.setChecked(False)
        self.help_btn.setToolTip('Show or hide option explanations and usage guide')
        header_row.addWidget(self.help_btn)
        main_layout.addLayout(header_row)

        # Collapsible Help Guide frame
        self.help_frame = QFrame(container)
        self.help_frame.setFrameShape(getattr(QFrame, 'Shape', QFrame).StyledPanel)
        self.help_frame.setVisible(False)
        help_layout = QVBoxLayout(self.help_frame)
        help_layout.setContentsMargins(8, 6, 8, 6)
        help_label = QLabel(HELP_HTML, self.help_frame)
        help_label.setWordWrap(True)
        help_layout.addWidget(help_label)
        main_layout.addWidget(self.help_frame)

        # 1. Layer selection (for BOTH line and point features)
        layers_group = QGroupBox('Layers', container)
        layers_layout = QVBoxLayout(layers_group)
        layers_layout.setSpacing(6)

        line_row = QHBoxLayout()
        line_row.addWidget(QLabel('Line layer:', layers_group))
        self.line_layer_combo = QgsMapLayerComboBox(layers_group)
        self.line_layer_combo.setFilters(map_layer_filter_line())
        self.line_layer_combo.setAllowEmptyLayer(True)
        line_row.addWidget(self.line_layer_combo, 1)
        layers_layout.addLayout(line_row)

        point_row = QHBoxLayout()
        point_row.addWidget(QLabel('Point layer:', layers_group))
        self.point_layer_combo = QgsMapLayerComboBox(layers_group)
        self.point_layer_combo.setFilters(map_layer_filter_point())
        self.point_layer_combo.setAllowEmptyLayer(True)
        point_row.addWidget(self.point_layer_combo, 1)
        layers_layout.addLayout(point_row)

        sel_row = QHBoxLayout()
        sel_col = QVBoxLayout()
        sel_col.setSpacing(2)
        self.selected_only_cb = QCheckBox('Selected line features only', layers_group)
        self.selected_points_only_cb = QCheckBox('Selected point features only', layers_group)
        sel_col.addWidget(self.selected_only_cb)
        sel_col.addWidget(self.selected_points_only_cb)
        sel_row.addLayout(sel_col, 1)
        sel_row.addWidget(OptionVisualDiagram('selected_only', layers_group))
        layers_layout.addLayout(sel_row)

        main_layout.addWidget(layers_group)

        # 2. Endpoint validation banner
        self.validation_frame = QFrame(container)
        self.validation_frame.setFrameShape(getattr(QFrame, 'Shape', QFrame).StyledPanel)
        val_layout = QVBoxLayout(self.validation_frame)
        val_layout.setContentsMargins(8, 6, 8, 6)
        val_layout.setSpacing(4)

        self.validation_label = QLabel('Select a Line layer and a Point layer.', self.validation_frame)
        self.validation_label.setWordWrap(True)
        val_layout.addWidget(self.validation_label)

        val_btn_row = QHBoxLayout()
        self.recheck_btn = QPushButton('Re-check Endpoints', self.validation_frame)
        self.select_unmatched_btn = QPushButton('Select && Zoom Unmatched', self.validation_frame)
        self.select_unmatched_btn.setToolTip(
            'Selects unmatched points on the map so you can snap them to a line endpoint, '
            'increase Tolerance, or continue to ignore them.'
        )
        self.select_unmatched_btn.setVisible(False)
        val_btn_row.addWidget(self.recheck_btn)
        val_btn_row.addWidget(self.select_unmatched_btn)
        val_btn_row.addStretch(1)
        val_layout.addLayout(val_btn_row)

        main_layout.addWidget(self.validation_frame)

        # 3. Direction Mode with visual diagrams
        dir_group = QGroupBox('Line Direction', container)
        dir_layout = QVBoxLayout(dir_group)
        dir_layout.setSpacing(6)

        self.towards_card = DirectionOptionCard(
            DirectionMode.TOWARDS_POINT,
            'Towards Point (End at Point)',
            'Line ends at the reference point. Reverses lines whose start touches the point.',
            dir_group,
        )
        self.from_card = DirectionOptionCard(
            DirectionMode.FROM_POINT,
            'From Point (Start at Point)',
            'Line starts at the reference point. Reverses lines whose end touches the point.',
            dir_group,
        )
        self.towards_card.setChecked(True)

        dir_layout.addWidget(self.towards_card)
        dir_layout.addWidget(self.from_card)
        main_layout.addWidget(dir_group)

        # 4. Matching & preview options (each with visual guidance)
        opts_group = QGroupBox('Matching && Preview', container)
        opts_layout = QVBoxLayout(opts_group)
        opts_layout.setSpacing(6)

        tol_row = QHBoxLayout()
        tol_row.addWidget(QLabel('Tolerance:', opts_group))
        self.tolerance_spin = QDoubleSpinBox(opts_group)
        self.tolerance_spin.setDecimals(6)
        self.tolerance_spin.setRange(0.0, 1000000.0)
        self.tolerance_spin.setSingleStep(0.1)
        self.tolerance_spin.setValue(0.0)
        self.tolerance_spin.setToolTip(
            'Distance tolerance in line layer CRS units (use a Projected CRS for meters). '
            '0 requires exact endpoint touch.'
        )
        tol_row.addWidget(self.tolerance_spin, 1)
        self.tol_unit_label = QLabel('', opts_group)
        tol_row.addWidget(self.tol_unit_label)
        tol_row.addWidget(OptionVisualDiagram('tolerance', opts_group))
        opts_layout.addLayout(tol_row)

        self.crs_warning_label = QLabel('', opts_group)
        self.crs_warning_label.setWordWrap(True)
        self.crs_warning_label.setStyleSheet('color: #c92a2a;')
        self.crs_warning_label.setVisible(False)
        opts_layout.addWidget(self.crs_warning_label)

        prop_row = QHBoxLayout()
        prop_col = QVBoxLayout()
        prop_col.setSpacing(1)
        self.propagate_cb = QCheckBox('Follow connected line chain (multi-hop)', opts_group)
        self.propagate_cb.setToolTip(
            'Also orient downstream/upstream lines connected end-to-end even when '
            'no point sits on intermediate junctions.'
        )
        prop_hint = QLabel(
            'Also aligns lines connected end-to-end beyond the first point-touched line.',
            opts_group,
        )
        prop_hint.setWordWrap(True)
        prop_hint_font = prop_hint.font()
        prop_hint_font.setPointSize(max(7, prop_hint_font.pointSize() - 1))
        prop_hint.setFont(prop_hint_font)
        prop_col.addWidget(self.propagate_cb)
        prop_col.addWidget(prop_hint)
        prop_row.addLayout(prop_col, 1)
        prop_row.addWidget(OptionVisualDiagram('propagate', opts_group))
        opts_layout.addLayout(prop_row)

        arrow_row = QHBoxLayout()
        self.arrows_cb = QCheckBox('Show direction arrows on layer', opts_group)
        self.arrows_cb.setToolTip(
            'Temporarily displays filled orange arrowheads along the line layer; '
            'uncheck to restore original style.'
        )
        arrow_row.addWidget(self.arrows_cb, 1)
        arrow_row.addWidget(OptionVisualDiagram('arrows', opts_group))
        opts_layout.addLayout(arrow_row)

        main_layout.addWidget(opts_group)

        # 5. Backup & Save safety (double && avoids mnemonic underscore)
        backup_group = QGroupBox('Backup && Save Safety', container)
        backup_layout = QVBoxLayout(backup_group)
        backup_layout.setSpacing(5)

        backup_top = QHBoxLayout()
        self.backup_cb = QCheckBox('Create backup GeoPackage (.gpkg) before editing', backup_group)
        self.backup_cb.setChecked(True)
        backup_top.addWidget(self.backup_cb, 1)
        backup_top.addWidget(OptionVisualDiagram('backup', backup_group))
        backup_layout.addLayout(backup_top)

        # Hidden whenever Backup is unchecked
        self.backup_location_widget = QWidget(backup_group)
        bl_layout = QVBoxLayout(self.backup_location_widget)
        bl_layout.setContentsMargins(0, 0, 0, 0)
        bl_layout.setSpacing(4)

        self.backup_status_label = QLabel('', self.backup_location_widget)
        self.backup_status_label.setWordWrap(True)
        bl_layout.addWidget(self.backup_status_label)

        folder_row = QHBoxLayout()
        self.browse_backup_btn = QPushButton('Change Backup Location...', self.backup_location_widget)
        self.clear_backup_dir_btn = QPushButton('Reset to Layer Folder', self.backup_location_widget)
        self.clear_backup_dir_btn.setVisible(False)
        folder_row.addWidget(self.browse_backup_btn)
        folder_row.addWidget(self.clear_backup_dir_btn)
        folder_row.addStretch(1)
        bl_layout.addLayout(folder_row)
        backup_layout.addWidget(self.backup_location_widget)

        self.backup_off_note = QLabel(
            'Backup is OFF -> Auto-save is disabled to prevent accidental permanent edits. '
            'Check "Create backup" above to enable Auto-save.',
            backup_group,
        )
        self.backup_off_note.setWordWrap(True)
        self.backup_off_note.setStyleSheet('color: #b45309;')
        self.backup_off_note.setVisible(False)
        backup_layout.addWidget(self.backup_off_note)

        self.auto_save_cb = QCheckBox('Auto-save edits after run', backup_group)
        self.auto_save_cb.setChecked(False)
        self.auto_save_cb.setToolTip(
            'Leave unchecked to keep layer in Edit Mode so you can inspect and Undo/Redo before saving.'
        )
        backup_layout.addWidget(self.auto_save_cb)

        main_layout.addWidget(backup_group)

        # 6. Action & Edit controls
        self.run_btn = QPushButton('Run Path Sorting', container)
        run_font = self.run_btn.font()
        run_font.setBold(True)
        self.run_btn.setFont(run_font)
        self.run_btn.setMinimumHeight(32)
        main_layout.addWidget(self.run_btn)

        edit_row = QHBoxLayout()
        self.undo_btn = QPushButton('Undo', container)
        self.redo_btn = QPushButton('Redo', container)
        self.save_btn = QPushButton('Save Edits', container)
        self.restore_btn = QPushButton('Restore Backup', container)
        edit_row.addWidget(self.undo_btn)
        edit_row.addWidget(self.redo_btn)
        edit_row.addWidget(self.save_btn)
        edit_row.addWidget(self.restore_btn)
        main_layout.addLayout(edit_row)

        self.result_label = QLabel('', container)
        self.result_label.setWordWrap(True)
        main_layout.addWidget(self.result_label)

        main_layout.addStretch(1)
        scroll.setWidget(container)
        self.setWidget(scroll)

    def _connect_signals(self):
        self.help_btn.toggled.connect(self._on_help_toggled)
        self.line_layer_combo.layerChanged.connect(self._on_line_layer_changed)
        self.point_layer_combo.layerChanged.connect(self._on_inputs_changed)
        self.selected_only_cb.toggled.connect(self._on_inputs_changed)
        self.selected_points_only_cb.toggled.connect(self._on_inputs_changed)
        self.tolerance_spin.valueChanged.connect(self._on_inputs_changed)
        self.recheck_btn.clicked.connect(self._run_validation)
        self.select_unmatched_btn.clicked.connect(self._select_unmatched_points)

        self.towards_card.selected.connect(self._on_direction_selected)
        self.from_card.selected.connect(self._on_direction_selected)

        self.arrows_cb.toggled.connect(self._on_arrows_toggled)
        self.backup_cb.toggled.connect(self._update_backup_and_autosave_state)
        self.browse_backup_btn.clicked.connect(self._choose_backup_location)
        self.clear_backup_dir_btn.clicked.connect(self._clear_custom_backup_location)

        self.run_btn.clicked.connect(self._on_run_clicked)
        self.undo_btn.clicked.connect(self._on_undo_clicked)
        self.redo_btn.clicked.connect(self._on_redo_clicked)
        self.save_btn.clicked.connect(self._on_save_clicked)
        self.restore_btn.clicked.connect(self._on_restore_clicked)

    def _on_help_toggled(self, checked):
        self.help_frame.setVisible(bool(checked))
        self.help_btn.setText('Hide Help' if checked else '? Help')

    def _current_line_layer(self):
        return self.line_layer_combo.currentLayer()

    def _current_point_layer(self):
        return self.point_layer_combo.currentLayer()

    def _current_mode(self):
        if self.from_card.isChecked():
            return DirectionMode.FROM_POINT
        return DirectionMode.TOWARDS_POINT

    def _on_direction_selected(self, mode):
        if mode == DirectionMode.TOWARDS_POINT:
            if self.from_card.isChecked():
                self.from_card.setChecked(False)
        else:
            if self.towards_card.isChecked():
                self.towards_card.setChecked(False)

    def _on_line_layer_changed(self, layer):
        if self._connected_edit_layer is not None:
            try:
                self._connected_edit_layer.editingStarted.disconnect(self._update_edit_buttons)
                self._connected_edit_layer.editingStopped.disconnect(self._update_edit_buttons)
                if self._connected_edit_layer.undoStack():
                    self._connected_edit_layer.undoStack().indexChanged.disconnect(
                        self._update_edit_buttons
                    )
            except (TypeError, RuntimeError):
                pass
            self._connected_edit_layer = None

        if layer is not None and layer.isValid():
            self._connected_edit_layer = layer
            layer.editingStarted.connect(self._update_edit_buttons)
            layer.editingStopped.connect(self._update_edit_buttons)
            if layer.undoStack():
                layer.undoStack().indexChanged.connect(self._update_edit_buttons)

        self._custom_backup_path = None
        self.clear_backup_dir_btn.setVisible(False)
        self._sync_arrow_checkbox_to_layer(layer)
        self._refresh_all_states()

    def _on_inputs_changed(self, *_args):
        self._refresh_all_states()

    def _refresh_all_states(self):
        self._update_tolerance_unit()
        self._update_backup_and_autosave_state()
        self._run_validation()
        self._update_edit_buttons()

    def _update_tolerance_unit(self):
        line_layer = self._current_line_layer()
        if line_layer is not None and line_layer.isValid() and line_layer.crs().isValid():
            crs = line_layer.crs()
            unit_str = QgsUnitTypes.toAbbreviatedString(crs.mapUnits())
            if crs.isGeographic():
                self.tol_unit_label.setText(f'{unit_str or "deg"} (GCS)')
                self.crs_warning_label.setText(
                    f'Warning: Line layer CRS ({crs.authid() or "Geographic"}) is in degrees (GCS). '
                    'Distance tolerance in meters requires a Projected CRS (PCS); '
                    'non-zero tolerance here uses degrees.'
                )
                self.crs_warning_label.setVisible(True)
            else:
                self.tol_unit_label.setText(unit_str)
                self.crs_warning_label.setVisible(False)
        else:
            self.tol_unit_label.setText('')
            self.crs_warning_label.setVisible(False)

    def _update_backup_and_autosave_state(self):
        line_layer = self._current_line_layer()
        backup_enabled = self.backup_cb.isChecked()

        # Hide backup folder selector completely when Backup is OFF
        self.backup_location_widget.setVisible(backup_enabled)
        self.backup_off_note.setVisible(not backup_enabled)

        if not backup_enabled:
            self.auto_save_cb.setChecked(False)
            self.auto_save_cb.setEnabled(False)
            return

        if line_layer is None or not line_layer.isValid():
            self.backup_status_label.setText('Select a Line layer to set default backup path.')
            self.backup_status_label.setStyleSheet('')
            self.browse_backup_btn.setEnabled(False)
            self.auto_save_cb.setChecked(False)
            self.auto_save_cb.setEnabled(False)
            return

        self.browse_backup_btn.setEnabled(True)
        status = inspect_backup_destination(
            line_layer, custom_path=self._custom_backup_path
        )
        if status.writable:
            if self._custom_backup_path:
                display_path = self._custom_backup_path
            else:
                display_path = default_backup_file_path(line_layer)
            self.backup_status_label.setText(f'Default backup: {display_path}')
            self.backup_status_label.setStyleSheet('color: #2b8a3e;')
            self.auto_save_cb.setEnabled(True)
        else:
            self.backup_status_label.setText(
                f'Backup unavailable: {status.reason} '
                'Click "Change Backup Location..." to pick a local folder, or uncheck Backup.'
            )
            self.backup_status_label.setStyleSheet('color: #c92a2a;')
            self.auto_save_cb.setChecked(False)
            self.auto_save_cb.setEnabled(False)

    def _choose_backup_location(self):
        line_layer = self._current_line_layer()
        suggested = self._custom_backup_path or default_backup_file_path(line_layer)
        if suggested and not os.path.isabs(suggested):
            home_docs = os.path.join(os.path.expanduser('~'), 'Documents')
            base_dir = home_docs if os.path.isdir(home_docs) else os.path.expanduser('~')
            suggested = os.path.join(base_dir, suggested)

        chosen_path, _ = QFileDialog.getSaveFileName(
            self,
            'Select Backup GeoPackage Location',
            suggested,
            'GeoPackage (*.gpkg)',
        )
        if chosen_path:
            if not chosen_path.lower().endswith('.gpkg'):
                chosen_path += '.gpkg'
            self._custom_backup_path = chosen_path
            self.clear_backup_dir_btn.setVisible(True)
            self._update_backup_and_autosave_state()

    def _clear_custom_backup_location(self):
        self._custom_backup_path = None
        self.clear_backup_dir_btn.setVisible(False)
        self._update_backup_and_autosave_state()

    def _run_validation(self):
        line_layer = self._current_line_layer()
        point_layer = self._current_point_layer()

        if (
            line_layer is None
            or point_layer is None
            or not line_layer.isValid()
            or not point_layer.isValid()
        ):
            self._last_validation = None
            self.select_unmatched_btn.setVisible(False)
            self.validation_label.setText('Select both a Line layer and a Point layer.')
            self.validation_frame.setStyleSheet('')
            self.run_btn.setEnabled(False)
            return

        self.run_btn.setEnabled(True)
        val = validate_points_against_line_endpoints(
            line_layer,
            point_layer,
            tolerance=self.tolerance_spin.value(),
            selected_only=self.selected_only_cb.isChecked(),
            selected_points_only=self.selected_points_only_cb.isChecked(),
        )
        self._last_validation = val

        if val.total_points == 0:
            self.select_unmatched_btn.setVisible(False)
            scope_note = 'selected ' if self.selected_points_only_cb.isChecked() else ''
            self.validation_label.setText(f'Point layer has 0 valid {scope_note}point features.')
            self.validation_frame.setStyleSheet(
                'QFrame { border: 1px solid #e67700; border-radius: 4px; }'
            )
            return

        if val.has_warnings:
            parts = []
            if val.has_unmatched_points:
                unmatched = len(val.unmatched_point_ids)
                parts.append(
                    f'Warning: {unmatched} of {val.total_points} point(s) do NOT touch any '
                    f'line endpoint ({len(val.segment_only_point_ids)} on line segment/middle, '
                    f'{len(val.unconnected_point_ids)} unconnected).'
                )
                parts.append(
                    'Next step: Use "Select & Zoom Unmatched" to snap/inspect them on the map '
                    '(or raise Tolerance), or click Run to ignore them.'
                )
            if val.ambiguous_line_ids:
                parts.append(
                    f'{len(val.ambiguous_line_ids)} line(s) touch points at BOTH endpoints '
                    'and will be skipped.'
                )
            self.validation_label.setText('\n'.join(parts))
            self.validation_frame.setStyleSheet(
                'QFrame { border: 1px solid #e67700; border-radius: 4px; }'
            )
            self.select_unmatched_btn.setVisible(val.has_unmatched_points)
        else:
            self.validation_label.setText(
                f'Ready: All {val.total_points} point(s) touch line endpoints.'
            )
            self.validation_frame.setStyleSheet(
                'QFrame { border: 1px solid #2b8a3e; border-radius: 4px; }'
            )
            self.select_unmatched_btn.setVisible(False)

    def _select_unmatched_points(self):
        point_layer = self._current_point_layer()
        if point_layer is None or self._last_validation is None:
            return
        ids = self._last_validation.unmatched_point_ids
        point_layer.selectByIds(ids)
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().zoomToSelected(point_layer)
        if self.iface and self.iface.messageBar():
            self.iface.messageBar().pushMessage(
                'Path Sorting',
                f'Selected {len(ids)} unmatched point(s): snap them to a line endpoint '
                'or increase Tolerance to include them, or Run to ignore them.',
                level=message_level('Warning'),
                duration=8,
            )

    def _sync_arrow_checkbox_to_layer(self, layer):
        is_styled = layer is not None and layer.id() in self._saved_renderers
        self.arrows_cb.blockSignals(True)
        self.arrows_cb.setChecked(is_styled)
        self.arrows_cb.blockSignals(False)

    def _on_arrows_toggled(self, checked):
        line_layer = self._current_line_layer()
        if line_layer is None or not line_layer.isValid():
            return

        lid = line_layer.id()
        if checked:
            if lid not in self._saved_renderers and line_layer.renderer() is not None:
                self._saved_renderers[lid] = line_layer.renderer().clone()
            symbol = QgsLineSymbol.createSimple({'color': '#0b7285', 'width': '0.7'})

            # Interval arrowheads along long lines
            interval_marker = QgsMarkerLineSymbolLayer()
            interval_marker.setRotateSymbols(True)
            interval_marker.setInterval(14.0)
            placement_enum = getattr(
                Qgis, 'MarkerLinePlacement', getattr(QgsTemplatedLineSymbolLayerBase, 'Placement', None)
            )
            if hasattr(interval_marker, 'setPlacements') and placement_enum is not None:
                interval_marker.setPlacements(placement_enum.Interval)
            elif hasattr(interval_marker, 'setPlacement') and placement_enum is not None:
                interval_marker.setPlacement(placement_enum.Interval)
            arrow_interval = QgsSimpleMarkerSymbolLayer.create({
                'name': 'filled_arrowhead',
                'size': '4.2',
                'color': '#d9480f',
                'outline_color': '#ffffff',
                'outline_width': '0.35',
            })
            interval_marker.subSymbol().changeSymbolLayer(0, arrow_interval)
            symbol.appendSymbolLayer(interval_marker)

            # Central arrowhead ensures short segments also show a clear arrow
            center_marker = QgsMarkerLineSymbolLayer()
            center_marker.setRotateSymbols(True)
            if hasattr(center_marker, 'setPlacements') and placement_enum is not None:
                center_marker.setPlacements(placement_enum.CentralPoint)
            elif hasattr(center_marker, 'setPlacement') and placement_enum is not None:
                center_marker.setPlacement(placement_enum.CentralPoint)
            arrow_center = QgsSimpleMarkerSymbolLayer.create({
                'name': 'filled_arrowhead',
                'size': '4.4',
                'color': '#d9480f',
                'outline_color': '#ffffff',
                'outline_width': '0.35',
            })
            center_marker.subSymbol().changeSymbolLayer(0, arrow_center)
            symbol.appendSymbolLayer(center_marker)

            line_layer.setRenderer(QgsSingleSymbolRenderer(symbol))
        else:
            prev = self._saved_renderers.pop(lid, None)
            if prev is not None:
                line_layer.setRenderer(prev)

        line_layer.triggerRepaint()
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()

    def restore_all_renderers(self):
        """Restore any temporarily styled layer renderers when unloading plugin."""
        project = QgsProject.instance()
        for lid, renderer in list(self._saved_renderers.items()):
            layer = project.mapLayer(lid)
            if layer is not None:
                layer.setRenderer(renderer)
                layer.triggerRepaint()
        self._saved_renderers.clear()

    def _on_run_clicked(self):
        line_layer = self._current_line_layer()
        point_layer = self._current_point_layer()
        if line_layer is None or point_layer is None:
            return

        create_backup = self.backup_cb.isChecked()
        if create_backup:
            status = inspect_backup_destination(
                line_layer, custom_path=self._custom_backup_path
            )
            if not status.writable:
                QMessageBox.critical(
                    self,
                    'Path Sorting - Backup Error',
                    f'Cannot write GeoPackage backup:\n{status.reason}\n\n'
                    'Please click "Change Backup Location..." to pick a local folder, '
                    'or uncheck "Create backup GeoPackage (.gpkg)".',
                )
                return

        self._run_validation()
        val = self._last_validation
        gcs_tol_warn = (
            line_layer.crs().isValid()
            and line_layer.crs().isGeographic()
            and self.tolerance_spin.value() > 0
        )
        if (val is not None and val.has_warnings) or gcs_tol_warn:
            warn_lines = []
            if gcs_tol_warn:
                warn_lines.append(
                    f'Line layer is in a Geographic CRS ({line_layer.crs().authid() or "GCS"}, degrees), '
                    f'so Tolerance = {self.tolerance_spin.value()} is measured in degrees, not meters.'
                )
            if val is not None and val.has_unmatched_points:
                warn_lines.append(
                    f'{len(val.unmatched_point_ids)} of {val.total_points} point(s) do not touch '
                    f'any line endpoint ({len(val.segment_only_point_ids)} on line segments/middle, '
                    f'{len(val.unconnected_point_ids)} unconnected).'
                )
                warn_lines.append(
                    'Only endpoint touches are considered; unmatched points will be ignored.'
                )
            if val is not None and val.ambiguous_line_ids:
                warn_lines.append(
                    f'{len(val.ambiguous_line_ids)} line(s) touch points at both endpoints and will be skipped.'
                )
            warn_lines.append('\nDo you want to continue?')
            box = QMessageBox(self)
            box.setIcon(getattr(QMessageBox, 'Icon', QMessageBox).Warning)
            box.setWindowTitle('Path Sorting - Pre-Run Warning')
            box.setText('\n'.join(warn_lines))
            box.setStandardButtons(msgbox_buttons_yes_no())
            if exec_widget(box) != msgbox_yes():
                return

        auto_save = self.auto_save_cb.isChecked() and create_backup
        res = sort_line_directions(
            line_layer=line_layer,
            point_layer=point_layer,
            mode=self._current_mode(),
            tolerance=self.tolerance_spin.value(),
            selected_only=self.selected_only_cb.isChecked(),
            selected_points_only=self.selected_points_only_cb.isChecked(),
            propagate=self.propagate_cb.isChecked(),
            create_backup=create_backup,
            custom_backup_path=self._custom_backup_path,
            auto_save=auto_save,
        )

        if res.error:
            QMessageBox.critical(self, 'Path Sorting - Error', res.error)
            return

        if res.backup_path:
            self._last_backup_path = res.backup_path
            self._last_backup_layer_id = line_layer.id()

        line_layer.triggerRepaint()
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()

        state_text = 'Saved to layer' if res.saved else 'Left in Edit Mode (unsaved - Undo/Redo available)'
        summary = (
            f'Checked: {res.checked_lines} | Reversed: {res.reversed_lines} '
            f'(direct: {res.direct_reversed_lines}, propagated: {res.propagated_reversed_lines}) | '
            f'Already aligned: {res.already_aligned_lines} | '
            f'Skipped both-ends: {res.ambiguous_skipped_lines}\n'
            f'Status: {state_text}'
        )
        if res.backup_path:
            summary += f'\nBackup: {res.backup_path}'
        self.result_label.setText(summary)

        if self.iface and self.iface.messageBar():
            msg = (
                f'Reversed {res.reversed_lines} of {res.checked_lines} line(s).'
                if res.reversed_lines > 0
                else 'No line directions needed reversal.'
            )
            self.iface.messageBar().pushMessage(
                'Path Sorting', msg, level=message_level('Info')
            )

        self._update_edit_buttons()

    def _update_edit_buttons(self, *_args):
        line_layer = self._current_line_layer()
        editable = line_layer is not None and line_layer.isValid() and line_layer.isEditable()
        stack = line_layer.undoStack() if editable else None

        self.undo_btn.setEnabled(bool(stack and stack.canUndo()))
        self.redo_btn.setEnabled(bool(stack and stack.canRedo()))
        self.save_btn.setEnabled(editable)
        self.restore_btn.setEnabled(line_layer is not None and line_layer.isValid())

    def _on_undo_clicked(self):
        line_layer = self._current_line_layer()
        if line_layer and line_layer.isEditable() and line_layer.undoStack().canUndo():
            line_layer.undoStack().undo()
            line_layer.triggerRepaint()
            if self.iface and self.iface.mapCanvas():
                self.iface.mapCanvas().refresh()
            self._update_edit_buttons()

    def _on_redo_clicked(self):
        line_layer = self._current_line_layer()
        if line_layer and line_layer.isEditable() and line_layer.undoStack().canRedo():
            line_layer.undoStack().redo()
            line_layer.triggerRepaint()
            if self.iface and self.iface.mapCanvas():
                self.iface.mapCanvas().refresh()
            self._update_edit_buttons()

    def _on_save_clicked(self):
        line_layer = self._current_line_layer()
        if line_layer and line_layer.isEditable():
            if line_layer.commitChanges():
                self.result_label.setText(self.result_label.text() + '\nEdits saved.')
                if self.iface and self.iface.messageBar():
                    self.iface.messageBar().pushMessage(
                        'Path Sorting', 'Layer edits saved.', level=message_level('Success')
                    )
            else:
                errors = '; '.join(line_layer.commitErrors())
                QMessageBox.critical(self, 'Path Sorting - Save Failed', errors)
            self._update_edit_buttons()

    def _on_restore_clicked(self):
        line_layer = self._current_line_layer()
        if line_layer is None or not line_layer.isValid():
            return

        backup_path = ''
        if (
            self._last_backup_path
            and self._last_backup_layer_id == line_layer.id()
            and os.path.isfile(self._last_backup_path)
        ):
            box = QMessageBox(self)
            box.setIcon(getattr(QMessageBox, 'Icon', QMessageBox).Question)
            box.setWindowTitle('Restore from Backup')
            box.setText(
                f'Restore geometries from latest backup?\n{self._last_backup_path}'
            )
            box.setStandardButtons(msgbox_buttons_yes_no())
            if exec_widget(box) == msgbox_yes():
                backup_path = self._last_backup_path

        if not backup_path:
            suggested = self._custom_backup_path or default_backup_file_path(line_layer)
            start_dir = os.path.dirname(suggested) if os.path.isabs(suggested) else ''
            backup_path, _ = QFileDialog.getOpenFileName(
                self,
                'Select Backup GeoPackage',
                start_dir if os.path.isdir(start_dir) else '',
                'GeoPackage (*.gpkg)',
            )
            if not backup_path:
                return

        count, err = restore_from_gpkg_backup(line_layer, backup_path, auto_save=False)
        if err:
            QMessageBox.critical(self, 'Path Sorting - Restore Error', err)
            return

        line_layer.triggerRepaint()
        if self.iface and self.iface.mapCanvas():
            self.iface.mapCanvas().refresh()
        self.result_label.setText(
            f'Restored {count} feature geometry(ies) from {os.path.basename(backup_path)} '
            '(in Edit Mode - click Save Edits to commit).'
        )
        self._update_edit_buttons()
