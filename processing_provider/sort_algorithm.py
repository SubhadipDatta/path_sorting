# -*- coding: utf-8 -*-
"""QGIS Processing algorithm for Path Sorting."""

from qgis.core import (
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsGeometry,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsSpatialIndex,
)

from ..core.direction_sorter import (
    DirectionMode,
    _extract_point_xy,
    _get_line_endpoints,
    compute_direction_plan,
    reverse_line_geometry,
)


class PathSortingAlgorithm(QgsProcessingAlgorithm):
    """Processing algorithm that outputs oriented line geometries."""

    INPUT_LINES = 'INPUT_LINES'
    INPUT_POINTS = 'INPUT_POINTS'
    DIRECTION_MODE = 'DIRECTION_MODE'
    TOLERANCE = 'TOLERANCE'
    PROPAGATE = 'PROPAGATE'
    OUTPUT = 'OUTPUT'

    def name(self):
        return 'sort_line_directions'

    def displayName(self):
        return 'Sort Line Directions by Reference Points'

    def group(self):
        return 'Vector geometry'

    def groupId(self):
        return 'vectorgeometry'

    def shortHelpString(self):
        return (
            'Reverses line features whose endpoints touch a reference point so that '
            'all connected lines either flow TOWARDS the point (end at point) or '
            'FROM the point (start at point). Only line endpoints are matched; points '
            'touching intermediate segments are ignored.'
        )

    def createInstance(self):
        return PathSortingAlgorithm()

    def initAlgorithm(self, config=None):
        source_line = getattr(QgsProcessing, 'SourceType', QgsProcessing).TypeVectorLine
        source_point = getattr(QgsProcessing, 'SourceType', QgsProcessing).TypeVectorPoint
        num_double = getattr(
            QgsProcessingParameterNumber, 'Type', QgsProcessingParameterNumber
        ).Double

        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_LINES,
                'Input line layer',
                [source_line],
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.INPUT_POINTS,
                'Reference point layer',
                [source_point],
            )
        )
        self.addParameter(
            QgsProcessingParameterEnum(
                self.DIRECTION_MODE,
                'Line direction relative to reference point',
                options=[
                    'Towards Point (Line End at Point)',
                    'From Point (Line Start at Point)',
                ],
                defaultValue=0,
            )
        )
        self.addParameter(
            QgsProcessingParameterNumber(
                self.TOLERANCE,
                'Endpoint snapping tolerance (in line layer units)',
                type=num_double,
                defaultValue=0.0,
                minValue=0.0,
            )
        )
        self.addParameter(
            QgsProcessingParameterBoolean(
                self.PROPAGATE,
                'Propagate direction along connected lines',
                defaultValue=False,
            )
        )
        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT,
                'Sorted lines',
            )
        )

    def processAlgorithm(self, parameters, context, feedback):
        line_source = self.parameterAsSource(parameters, self.INPUT_LINES, context)
        point_source = self.parameterAsSource(parameters, self.INPUT_POINTS, context)
        mode_idx = self.parameterAsEnum(parameters, self.DIRECTION_MODE, context)
        mode = DirectionMode.TOWARDS_POINT if mode_idx == 0 else DirectionMode.FROM_POINT
        tol = self.parameterAsDouble(parameters, self.TOLERANCE, context)
        propagate = self.parameterAsBoolean(parameters, self.PROPAGATE, context)

        (sink, dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT,
            context,
            line_source.fields(),
            line_source.wkbType(),
            line_source.sourceCrs(),
        )

        pt_idx = QgsSpatialIndex()
        pt_xy_map = {}
        transform = None
        if (
            point_source.sourceCrs().isValid()
            and line_source.sourceCrs().isValid()
            and point_source.sourceCrs() != line_source.sourceCrs()
        ):
            transform = QgsCoordinateTransform(
                point_source.sourceCrs(), line_source.sourceCrs(), context.project()
            )

        for pt_feat in point_source.getFeatures():
            pt_xy = _extract_point_xy(pt_feat.geometry(), transform=transform)
            if pt_xy is None:
                continue
            pt_xy_map[pt_feat.id()] = pt_xy
            pf = QgsFeature(pt_feat.id())
            pf.setGeometry(QgsGeometry.fromPointXY(pt_xy))
            pt_idx.addFeature(pf)

        features = list(line_source.getFeatures())
        line_endpoints = {}
        endpoint_coords = {}
        endpoint_idx = QgsSpatialIndex()
        next_ep_id = 1

        for feat in features:
            ep = _get_line_endpoints(feat.geometry())
            if ep is None:
                continue
            fid = feat.id()
            line_endpoints[fid] = ep
            for is_start, xy in ((True, ep[0]), (False, ep[1])):
                endpoint_coords[next_ep_id] = (fid, is_start, xy)
                ef = QgsFeature(next_ep_id)
                ef.setGeometry(QgsGeometry.fromPointXY(xy))
                endpoint_idx.addFeature(ef)
                next_ep_id += 1

        plan = compute_direction_plan(
            line_endpoints=line_endpoints,
            pt_xy_by_fid=pt_xy_map,
            pt_spatial_idx=pt_idx,
            endpoint_coords=endpoint_coords,
            endpoint_idx=endpoint_idx,
            mode=mode,
            tolerance=tol,
            propagate=propagate,
        )
        reverse_ids = set(plan['to_reverse'].keys())

        fast_insert = getattr(QgsFeatureSink, 'Flag', QgsFeatureSink).FastInsert
        total = len(features) or 1
        for idx, feat in enumerate(features):
            if feedback.isCanceled():
                break
            out_feat = QgsFeature(feat)
            if feat.id() in reverse_ids:
                rev = reverse_line_geometry(feat.geometry())
                if rev is not None:
                    out_feat.setGeometry(rev)
            sink.addFeature(out_feat, fast_insert)
            feedback.setProgress(int((idx + 1) * 100 / total))

        feedback.pushInfo(f'Reversed {len(reverse_ids)} of {len(features)} line feature(s).')
        return {self.OUTPUT: dest_id}
