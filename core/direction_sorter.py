# -*- coding: utf-8 -*-
"""Core line-direction sorting, endpoint validation, and GeoPackage backup engine."""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import os
import re
import tempfile

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsMultiLineString,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsSpatialIndex,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)

from .qt_compat import line_geometry_type, point_geometry_type

EXACT_EPSILON = 1e-9


class DirectionMode:
    """Supported line direction modes relative to reference points."""

    TOWARDS_POINT = 'towards_point'
    FROM_POINT = 'from_point'


@dataclass
class EndpointValidationResult:
    """Summary of pre-run point-to-line-endpoint validation."""

    total_points: int = 0
    matched_endpoint_point_ids: list = field(default_factory=list)
    segment_only_point_ids: list = field(default_factory=list)
    unconnected_point_ids: list = field(default_factory=list)
    ambiguous_line_ids: list = field(default_factory=list)
    empty_line_count: int = 0
    empty_point_count: int = 0

    @property
    def unmatched_point_ids(self):
        return self.segment_only_point_ids + self.unconnected_point_ids

    @property
    def has_unmatched_points(self):
        return bool(self.segment_only_point_ids or self.unconnected_point_ids)

    @property
    def has_warnings(self):
        return self.has_unmatched_points or bool(self.ambiguous_line_ids)


@dataclass
class BackupDestinationStatus:
    """Details about whether a local GeoPackage backup can be written."""

    writable: bool
    target_dir: str = ''
    reason: str = ''
    is_remote_or_memory: bool = False


@dataclass
class SortResult:
    """Summary of a Path Sorting run."""

    checked_lines: int = 0
    reversed_lines: int = 0
    direct_reversed_lines: int = 0
    propagated_reversed_lines: int = 0
    already_aligned_lines: int = 0
    ambiguous_skipped_lines: int = 0
    unmatched_lines: int = 0
    empty_skipped_lines: int = 0
    reversed_feature_ids: list = field(default_factory=list)
    ambiguous_feature_ids: list = field(default_factory=list)
    backup_path: str = ''
    saved: bool = False
    error: str = ''


def _effective_tolerance(tolerance):
    return max(float(tolerance or 0.0), EXACT_EPSILON)


def _get_line_endpoints(geom):
    """Return (start_point_xy, end_point_xy) for single or multi-part line geometry."""
    if geom is None or geom.isNull() or geom.isEmpty():
        return None

    abstract_geom = geom.constGet()
    if abstract_geom is None:
        return None

    if geom.isMultipart():
        parts = [
            part for part in geom.asGeometryCollection()
            if part is not None and not part.isNull() and not part.isEmpty()
        ]
        if not parts:
            return None
        first_part = parts[0].constGet()
        last_part = parts[-1].constGet()
        p_start = first_part.startPoint()
        p_end = last_part.endPoint()
        return QgsPointXY(p_start.x(), p_start.y()), QgsPointXY(p_end.x(), p_end.y())

    p_start = abstract_geom.startPoint()
    p_end = abstract_geom.endPoint()
    return QgsPointXY(p_start.x(), p_start.y()), QgsPointXY(p_end.x(), p_end.y())


def reverse_line_geometry(geom):
    """Return a new QgsGeometry with reversed vertex (and multi-part) order."""
    if geom is None or geom.isNull() or geom.isEmpty():
        return None

    if geom.isMultipart():
        parts = [
            part for part in geom.asGeometryCollection()
            if part is not None and not part.isNull() and not part.isEmpty()
        ]
        if not parts:
            return None
        multi = QgsMultiLineString()
        for part in reversed(parts):
            reversed_part = part.constGet().reversed()
            multi.addGeometry(reversed_part)
        return QgsGeometry(multi)

    reversed_geom = geom.constGet().reversed()
    return QgsGeometry(reversed_geom)


def _build_point_transform(point_layer, line_layer):
    """Return QgsCoordinateTransform from point_layer CRS to line_layer CRS, or None."""
    if not point_layer or not line_layer:
        return None
    src_crs = point_layer.crs()
    dst_crs = line_layer.crs()
    if src_crs.isValid() and dst_crs.isValid() and src_crs != dst_crs:
        return QgsCoordinateTransform(src_crs, dst_crs, QgsProject.instance())
    return None


def _extract_point_xy(pt_geom, transform=None):
    """Extract representative QgsPointXY from Point or MultiPoint geometry."""
    if pt_geom is None or pt_geom.isNull() or pt_geom.isEmpty():
        return None
    work_geom = QgsGeometry(pt_geom)
    if transform is not None:
        work_geom.transform(transform)
    if work_geom.isMultipart():
        pts = work_geom.asMultiPoint()
        return pts[0] if pts else None
    return work_geom.asPoint()


def _iter_line_features(line_layer, selected_only=False):
    if selected_only:
        return line_layer.getSelectedFeatures()
    return line_layer.getFeatures()


def _build_endpoint_index(line_layer, selected_only=False):
    """Build endpoint metadata and spatial index for line features."""
    endpoint_coords = {}  # endpoint_id -> (fid, is_start, QgsPointXY)
    line_endpoints = {}   # fid -> (start_xy, end_xy)
    line_geoms = {}       # fid -> QgsGeometry
    line_spatial_idx = QgsSpatialIndex()
    endpoint_idx = QgsSpatialIndex()
    empty_count = 0
    next_ep_id = 1

    for feat in _iter_line_features(line_layer, selected_only=selected_only):
        geom = feat.geometry()
        endpoints = _get_line_endpoints(geom)
        if endpoints is None:
            empty_count += 1
            continue

        fid = feat.id()
        start_xy, end_xy = endpoints
        line_endpoints[fid] = (start_xy, end_xy)
        line_geoms[fid] = QgsGeometry(geom)

        line_feat = QgsFeature(fid)
        line_feat.setGeometry(geom)
        line_spatial_idx.addFeature(line_feat)

        for is_start, pt_xy in ((True, start_xy), (False, end_xy)):
            ep_id = next_ep_id
            next_ep_id += 1
            endpoint_coords[ep_id] = (fid, is_start, pt_xy)
            ep_feat = QgsFeature(ep_id)
            ep_feat.setGeometry(QgsGeometry.fromPointXY(pt_xy))
            endpoint_idx.addFeature(ep_feat)

    return {
        'endpoint_coords': endpoint_coords,
        'line_endpoints': line_endpoints,
        'line_geoms': line_geoms,
        'line_spatial_idx': line_spatial_idx,
        'endpoint_idx': endpoint_idx,
        'empty_count': empty_count,
    }


def _collect_point_records(point_layer, line_layer, selected_only=False):
    """Return list of (point_fid, QgsPointXY, QgsGeometry) in line_layer CRS, plus empty count."""
    transform = _build_point_transform(point_layer, line_layer)
    records = []
    empty_count = 0
    feats = (
        point_layer.getSelectedFeatures()
        if selected_only
        else point_layer.getFeatures()
    )
    for feat in feats:
        pt_xy = _extract_point_xy(feat.geometry(), transform=transform)
        if pt_xy is None:
            empty_count += 1
            continue
        records.append((feat.id(), pt_xy, QgsGeometry.fromPointXY(pt_xy)))
    return records, empty_count


def _search_rect(pt_xy, tol):
    return QgsRectangle(
        pt_xy.x() - tol,
        pt_xy.y() - tol,
        pt_xy.x() + tol,
        pt_xy.y() + tol,
    )


def validate_points_against_line_endpoints(
    line_layer,
    point_layer,
    tolerance=0.0,
    selected_only=False,
    selected_points_only=False,
):
    """Validate that points touch line endpoints rather than intermediate segments or nothing."""
    result = EndpointValidationResult()
    if (
        line_layer is None
        or point_layer is None
        or line_layer.geometryType() != line_geometry_type()
        or point_layer.geometryType() != point_geometry_type()
    ):
        return result

    tol = _effective_tolerance(tolerance)
    index_data = _build_endpoint_index(line_layer, selected_only=selected_only)
    result.empty_line_count = index_data['empty_count']

    point_records, empty_pts = _collect_point_records(
        point_layer, line_layer, selected_only=selected_points_only
    )
    result.empty_point_count = empty_pts
    result.total_points = len(point_records)

    endpoint_coords = index_data['endpoint_coords']
    endpoint_idx = index_data['endpoint_idx']
    line_spatial_idx = index_data['line_spatial_idx']
    line_geoms = index_data['line_geoms']

    line_touch_flags = {fid: [False, False] for fid in index_data['line_endpoints']}

    for pt_fid, pt_xy, pt_geom in point_records:
        rect = _search_rect(pt_xy, tol)
        candidate_ep_ids = endpoint_idx.intersects(rect)
        matched_any_endpoint = False

        for ep_id in candidate_ep_ids:
            line_fid, is_start, ep_xy = endpoint_coords[ep_id]
            if pt_xy.distance(ep_xy) <= tol:
                matched_any_endpoint = True
                if is_start:
                    line_touch_flags[line_fid][0] = True
                else:
                    line_touch_flags[line_fid][1] = True

        if matched_any_endpoint:
            result.matched_endpoint_point_ids.append(pt_fid)
            continue

        # Not touching any endpoint: check if it touches a segment / middle of any line
        candidate_line_ids = line_spatial_idx.intersects(rect)
        touches_segment = False
        for line_fid in candidate_line_ids:
            if pt_geom.distance(line_geoms[line_fid]) <= tol:
                touches_segment = True
                break

        if touches_segment:
            result.segment_only_point_ids.append(pt_fid)
        else:
            result.unconnected_point_ids.append(pt_fid)

    for line_fid, (start_hit, end_hit) in line_touch_flags.items():
        if start_hit and end_hit:
            result.ambiguous_line_ids.append(line_fid)

    return result


def _extract_local_source_path(layer):
    """Extract local file path from a vector layer dataSourceUri, or '' if remote/memory."""
    if layer is None or not layer.isValid():
        return ''

    provider = layer.providerType().lower()
    if provider == 'memory':
        return ''

    uri = layer.dataProvider().dataSourceUri()
    if not uri:
        return ''

    # Common remote/database providers or URLs
    lower_uri = uri.lower()
    if any(
        prefix in lower_uri
        for prefix in ('http://', 'https://', 'dbname=', 'host=', 'service=', 'wfs', 'url=')
    ):
        return ''

    # OGR / SpatiaLite URIs often append |layername=... or |subset=...
    candidate = uri.split('|', 1)[0].strip()
    if candidate.startswith('file://'):
        candidate = candidate[7:]

    # SpatiaLite URI format: dbname='C:/path/file.sqlite' ...
    if not os.path.exists(candidate) and 'dbname=' not in lower_uri:
        return ''

    if os.path.isfile(candidate):
        return candidate
    if os.path.isdir(candidate):
        return candidate
    return ''


def _is_dir_writable(directory):
    """Check whether a directory exists and allows creating a file."""
    if not directory or not os.path.isdir(directory):
        return False
    try:
        fd, test_path = tempfile.mkstemp(prefix='.ps_write_test_', dir=directory)
        os.close(fd)
        os.remove(test_path)
        return True
    except OSError:
        return False


def default_backup_file_path(line_layer):
    """Return suggested GeoPackage backup file path in the source layer's folder."""
    if line_layer is None or not line_layer.isValid():
        return ''
    safe_name = _sanitize_filename(line_layer.name())
    status = inspect_backup_destination(line_layer)
    if status.writable and status.target_dir:
        return os.path.join(status.target_dir, f'{safe_name}_backup.gpkg')
    return f'{safe_name}_backup.gpkg'


def inspect_backup_destination(line_layer, custom_dir=None, custom_path=None):
    """Check whether a GeoPackage backup can be written for line_layer."""
    if custom_path:
        parent_dir = os.path.dirname(os.path.abspath(custom_path))
        if _is_dir_writable(parent_dir):
            return BackupDestinationStatus(writable=True, target_dir=parent_dir)
        return BackupDestinationStatus(
            writable=False,
            target_dir=parent_dir,
            reason=f'Selected backup folder is not writable: {parent_dir}',
        )

    if custom_dir:
        custom_dir = os.path.abspath(custom_dir)
        if _is_dir_writable(custom_dir):
            return BackupDestinationStatus(writable=True, target_dir=custom_dir)
        return BackupDestinationStatus(
            writable=False,
            target_dir=custom_dir,
            reason=f'Selected backup folder is not writable: {custom_dir}',
        )

    source_path = _extract_local_source_path(line_layer)
    if not source_path:
        return BackupDestinationStatus(
            writable=False,
            is_remote_or_memory=True,
            reason=(
                'Source layer is in-memory or stored at a remote/database location '
                'without a local folder.'
            ),
        )

    source_dir = source_path if os.path.isdir(source_path) else os.path.dirname(source_path)
    if not _is_dir_writable(source_dir):
        return BackupDestinationStatus(
            writable=False,
            target_dir=source_dir,
            reason=f'Source folder is read-only or not writable: {source_dir}',
        )

    return BackupDestinationStatus(writable=True, target_dir=source_dir)


def _sanitize_filename(name):
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', name or 'layer').strip('._')
    return cleaned or 'layer'


def create_gpkg_backup(line_layer, custom_dir=None, custom_path=None):
    """Write a GeoPackage backup of line_layer.

    Returns (success: bool, backup_path: str, error_message: str).
    """
    status = inspect_backup_destination(
        line_layer, custom_dir=custom_dir, custom_path=custom_path
    )
    if not status.writable:
        return False, '', status.reason

    safe_name = _sanitize_filename(line_layer.name())
    if custom_path:
        backup_path = os.path.abspath(custom_path)
        if not backup_path.lower().endswith('.gpkg'):
            backup_path += '.gpkg'
    else:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        backup_path = os.path.join(status.target_dir, f'{safe_name}_backup_{timestamp}.gpkg')
        counter = 1
        while os.path.exists(backup_path):
            backup_path = os.path.join(
                status.target_dir, f'{safe_name}_backup_{timestamp}_{counter}.gpkg'
            )
            counter += 1

    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = 'GPKG'
    options.fileEncoding = 'UTF-8'
    options.layerName = safe_name

    transform_ctx = QgsProject.instance().transformContext()
    if hasattr(QgsVectorFileWriter, 'writeAsVectorFormatV3'):
        err_tuple = QgsVectorFileWriter.writeAsVectorFormatV3(
            line_layer, backup_path, transform_ctx, options
        )
    elif hasattr(QgsVectorFileWriter, 'writeAsVectorFormatV2'):
        err_tuple = QgsVectorFileWriter.writeAsVectorFormatV2(
            line_layer, backup_path, transform_ctx, options
        )
    else:
        err_code = QgsVectorFileWriter.writeAsVectorFormat(
            line_layer, backup_path, 'UTF-8', line_layer.crs(), 'GPKG'
        )
        err_tuple = (err_code, '')

    err_code = err_tuple[0]
    err_msg = err_tuple[1] if len(err_tuple) > 1 else ''
    no_error = getattr(QgsVectorFileWriter, 'WriterError', QgsVectorFileWriter).NoError
    if err_code != no_error:
        return False, '', f'Failed to write GeoPackage backup: {err_msg or err_code}'

    return True, backup_path, ''


def restore_from_gpkg_backup(line_layer, backup_path, auto_save=False):
    """Restore line_layer geometries from a GeoPackage backup file.

    Returns (restored_count: int, error_message: str).
    """
    if line_layer is None or not line_layer.isValid():
        return 0, 'Line layer is invalid.'
    if not backup_path or not os.path.isfile(backup_path):
        return 0, f'Backup GeoPackage file not found: {backup_path}'

    backup_layer = QgsVectorLayer(backup_path, 'path_sorting_backup', 'ogr')
    if not backup_layer.isValid():
        return 0, f'Could not open backup GeoPackage: {backup_path}'

    backup_features = list(backup_layer.getFeatures())
    target_features = list(line_layer.getFeatures())

    backup_by_fid = {feat.id(): QgsGeometry(feat.geometry()) for feat in backup_features}
    target_fids = [feat.id() for feat in target_features]

    # Map by exact FID if all target FIDs exist in backup; otherwise fallback to positional match
    use_fid_map = all(fid in backup_by_fid for fid in target_fids) and len(backup_by_fid) == len(target_fids)
    if not use_fid_map and len(backup_features) != len(target_features):
        return 0, (
            f'Feature count mismatch between layer ({len(target_features)}) '
            f'and backup ({len(backup_features)}).'
        )

    if not line_layer.isEditable():
        if not line_layer.startEditing():
            return 0, 'Could not start editing on the line layer.'

    line_layer.beginEditCommand('Restore Path Sorting Backup')
    restored = 0
    try:
        for idx, target_feat in enumerate(target_features):
            fid = target_feat.id()
            backup_geom = backup_by_fid[fid] if use_fid_map else QgsGeometry(backup_features[idx].geometry())
            if line_layer.changeGeometry(fid, backup_geom):
                restored += 1
        line_layer.endEditCommand()
    except Exception as exc:
        line_layer.destroyEditCommand()
        return 0, str(exc)

    if auto_save:
        if not line_layer.commitChanges():
            errors = '; '.join(line_layer.commitErrors())
            return restored, f'Restored in edit buffer, but commit failed: {errors}'

    return restored, ''


def compute_direction_plan(
    line_endpoints,
    pt_xy_by_fid,
    pt_spatial_idx,
    endpoint_coords,
    endpoint_idx,
    mode=DirectionMode.TOWARDS_POINT,
    tolerance=0.0,
    propagate=False,
):
    """Compute which line feature IDs must be reversed to align with reference points.

    Returns a dict with:
      - 'to_reverse': dict[fid, bool] (True if directly matched, False if propagated)
      - 'already_aligned': int
      - 'ambiguous_ids': list[fid]
    """
    tol = _effective_tolerance(tolerance)

    def _touches_any_point(xy):
        rect = _search_rect(xy, tol)
        for pt_fid in pt_spatial_idx.intersects(rect):
            if xy.distance(pt_xy_by_fid[pt_fid]) <= tol:
                return True
        return False

    anchored_aligned = set()
    ambiguous_ids = []
    to_reverse = {}
    already_aligned = 0
    working_endpoints = dict(line_endpoints)

    for fid, (start_xy, end_xy) in working_endpoints.items():
        start_hit = _touches_any_point(start_xy)
        end_hit = _touches_any_point(end_xy)

        if start_hit and end_hit:
            ambiguous_ids.append(fid)
            continue

        if not start_hit and not end_hit:
            continue

        if mode == DirectionMode.TOWARDS_POINT:
            if start_hit:
                to_reverse[fid] = True
                working_endpoints[fid] = (end_xy, start_xy)
            else:
                already_aligned += 1
        else:  # FROM_POINT
            if end_hit:
                to_reverse[fid] = True
                working_endpoints[fid] = (end_xy, start_xy)
            else:
                already_aligned += 1
        anchored_aligned.add(fid)

    if propagate and anchored_aligned:
        visited = set(anchored_aligned) | set(ambiguous_ids)
        queue = deque(anchored_aligned)

        while queue:
            curr_fid = queue.popleft()
            curr_start, curr_end = working_endpoints[curr_fid]
            frontier_xy = curr_end if mode == DirectionMode.FROM_POINT else curr_start

            rect = _search_rect(frontier_xy, tol)
            neighbor_candidates = {}
            for ep_id in endpoint_idx.intersects(rect):
                nb_fid, _, _ = endpoint_coords[ep_id]
                if nb_fid in visited or nb_fid not in working_endpoints:
                    continue
                nb_start, nb_end = working_endpoints[nb_fid]
                start_dist = frontier_xy.distance(nb_start)
                end_dist = frontier_xy.distance(nb_end)
                if start_dist <= tol or end_dist <= tol:
                    neighbor_candidates[nb_fid] = (start_dist <= tol, end_dist <= tol)

            for nb_fid, (nb_start_hit, nb_end_hit) in neighbor_candidates.items():
                visited.add(nb_fid)
                if nb_start_hit and nb_end_hit:
                    ambiguous_ids.append(nb_fid)
                    continue

                nb_start, nb_end = working_endpoints[nb_fid]
                if mode == DirectionMode.FROM_POINT:
                    if nb_end_hit and not nb_start_hit:
                        to_reverse[nb_fid] = False
                        working_endpoints[nb_fid] = (nb_end, nb_start)
                    else:
                        already_aligned += 1
                else:  # TOWARDS_POINT
                    if nb_start_hit and not nb_end_hit:
                        to_reverse[nb_fid] = False
                        working_endpoints[nb_fid] = (nb_end, nb_start)
                    else:
                        already_aligned += 1

                queue.append(nb_fid)

    return {
        'to_reverse': to_reverse,
        'already_aligned': already_aligned,
        'ambiguous_ids': ambiguous_ids,
    }


def sort_line_directions(
    line_layer,
    point_layer,
    mode=DirectionMode.TOWARDS_POINT,
    tolerance=0.0,
    selected_only=False,
    selected_points_only=False,
    propagate=False,
    create_backup=True,
    custom_backup_dir=None,
    custom_backup_path=None,
    auto_save=False,
):
    """Reverse line features in-place so endpoints align with reference points.

    - TOWARDS_POINT: line END connects to the point (reverse if START touches point).
    - FROM_POINT: line START connects to the point (reverse if END touches point).
    """
    result = SortResult()
    if line_layer is None or not line_layer.isValid():
        result.error = 'Please select a valid Line layer.'
        return result
    if point_layer is None or not point_layer.isValid():
        result.error = 'Please select a valid Point layer.'
        return result
    if line_layer.geometryType() != line_geometry_type():
        result.error = 'Selected line layer does not contain line geometries.'
        return result
    if point_layer.geometryType() != point_geometry_type():
        result.error = 'Selected point layer does not contain point geometries.'
        return result

    if not create_backup:
        auto_save = False

    if create_backup:
        ok, backup_path, backup_err = create_gpkg_backup(
            line_layer,
            custom_dir=custom_backup_dir,
            custom_path=custom_backup_path,
        )
        if not ok:
            result.error = backup_err
            return result
        result.backup_path = backup_path

    index_data = _build_endpoint_index(line_layer, selected_only=selected_only)
    result.empty_skipped_lines = index_data['empty_count']

    line_endpoints = index_data['line_endpoints']
    line_geoms = index_data['line_geoms']
    endpoint_coords = index_data['endpoint_coords']
    endpoint_idx = index_data['endpoint_idx']

    result.checked_lines = len(line_endpoints)
    if result.checked_lines == 0:
        return result

    point_records, _ = _collect_point_records(
        point_layer, line_layer, selected_only=selected_points_only
    )
    pt_spatial_idx = QgsSpatialIndex()
    pt_xy_by_fid = {}
    for pt_fid, pt_xy, pt_geom in point_records:
        pt_xy_by_fid[pt_fid] = pt_xy
        pt_feat = QgsFeature(pt_fid)
        pt_feat.setGeometry(pt_geom)
        pt_spatial_idx.addFeature(pt_feat)

    plan = compute_direction_plan(
        line_endpoints=line_endpoints,
        pt_xy_by_fid=pt_xy_by_fid,
        pt_spatial_idx=pt_spatial_idx,
        endpoint_coords=endpoint_coords,
        endpoint_idx=endpoint_idx,
        mode=mode,
        tolerance=tolerance,
        propagate=propagate,
    )
    to_reverse = plan['to_reverse']
    result.already_aligned_lines = plan['already_aligned']
    result.ambiguous_feature_ids = plan['ambiguous_ids']
    result.ambiguous_skipped_lines = len(result.ambiguous_feature_ids)

    accounted = len(to_reverse) + result.already_aligned_lines + result.ambiguous_skipped_lines
    result.unmatched_lines = max(0, result.checked_lines - accounted)

    if to_reverse:
        if not line_layer.isEditable():
            if not line_layer.startEditing():
                result.error = 'Could not start an edit session on the line layer.'
                return result

        line_layer.beginEditCommand('Path Sorting')
        try:
            for fid, is_direct in to_reverse.items():
                reversed_geom = reverse_line_geometry(line_geoms[fid])
                if reversed_geom is None:
                    continue
                if line_layer.changeGeometry(fid, reversed_geom):
                    result.reversed_lines += 1
                    result.reversed_feature_ids.append(fid)
                    if is_direct:
                        result.direct_reversed_lines += 1
                    else:
                        result.propagated_reversed_lines += 1
            line_layer.endEditCommand()
        except Exception as exc:
            line_layer.destroyEditCommand()
            result.error = f'Error while reversing geometries: {exc}'
            return result

        if auto_save:
            if line_layer.commitChanges():
                result.saved = True
            else:
                errors = '; '.join(line_layer.commitErrors())
                result.error = f'Edits applied, but saving failed: {errors}'
                return result

    return result
