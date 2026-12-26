# -*- coding: utf-8 -*-
"""Custom QPainter visual direction option cards for Path Sorting."""

from qgis.PyQt.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from qgis.PyQt.QtWidgets import QFrame, QHBoxLayout, QLabel, QRadioButton, QVBoxLayout, QWidget

from ..core.direction_sorter import DirectionMode
from ..core.qt_compat import antialiasing_hint, brush_style, pen_style


class DirectionDiagramCanvas(QWidget):
    """Lightweight QPainter diagram illustrating line direction relative to a point."""

    def __init__(self, mode, parent=None):
        super().__init__(parent)
        self.mode = mode
        self._selected = False
        self.setMinimumSize(170, 44)
        self.setMaximumHeight(48)

    def setSelected(self, selected):
        self._selected = bool(selected)
        self.update()

    def sizeHint(self):
        return QSize(190, 44)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(antialiasing_hint(), True)

        rect = QRectF(self.rect()).adjusted(6, 4, -6, -4)
        palette = self.palette()
        text_color = palette.windowText().color()
        accent_color = palette.highlight().color() if self._selected else QColor('#0b7285')
        point_fill = QColor('#e67700') if self._selected else QColor('#d9480f')

        line_y = rect.center().y() - 5
        left_x = rect.left() + 18
        right_x = rect.right() - 18

        # Draw line shaft
        line_pen = QPen(accent_color, 2.4)
        line_pen.setCapStyle(getattr(Qt, 'PenCapStyle', Qt).RoundCap)
        painter.setPen(line_pen)
        painter.drawLine(QPointF(left_x, line_y), QPointF(right_x, line_y))

        # Draw directional arrowheads along the line (always pointing left -> right visually,
        # while the node position flips between End (right) and Start (left) so users see flow)
        # Actually: for TOWARDS_POINT: line goes Start -> End(Point) (right side has Point).
        # For FROM_POINT: line starts at Point (left side) -> flows outward to End (right side).
        arrow_positions = [
            left_x + (right_x - left_x) * 0.42,
            left_x + (right_x - left_x) * 0.72 if self.mode == DirectionMode.TOWARDS_POINT
            else left_x + (right_x - left_x) * 0.75,
        ]
        painter.setBrush(QBrush(accent_color))
        painter.setPen(QPen(pen_style('NoPen')))
        for tip_x in arrow_positions:
            poly = QPolygonF([
                QPointF(tip_x + 5, line_y),
                QPointF(tip_x - 4, line_y - 4.5),
                QPointF(tip_x - 4, line_y + 4.5),
            ])
            painter.drawPolygon(poly)

        # Draw reference point node
        node_x = right_x if self.mode == DirectionMode.TOWARDS_POINT else left_x
        painter.setBrush(QBrush(point_fill))
        painter.setPen(QPen(QColor('#ffffff'), 1.6))
        painter.drawEllipse(QPointF(node_x, line_y), 6.0, 6.0)

        # Draw endpoint labels below line
        label_font = QFont(self.font())
        label_font.setPointSize(max(7, label_font.pointSize() - 2))
        painter.setFont(label_font)
        painter.setPen(QPen(text_color))

        left_label = 'Start' if self.mode == DirectionMode.TOWARDS_POINT else 'Point (Start)'
        right_label = 'End (Point)' if self.mode == DirectionMode.TOWARDS_POINT else 'End'

        align_flags = getattr(Qt, 'AlignmentFlag', Qt)
        left_rect = QRectF(rect.left(), line_y + 8, rect.width() * 0.5, 16)
        right_rect = QRectF(rect.center().x(), line_y + 8, rect.width() * 0.5, 16)
        painter.drawText(left_rect, align_flags.AlignLeft | align_flags.AlignVCenter, left_label)
        painter.drawText(right_rect, align_flags.AlignRight | align_flags.AlignVCenter, right_label)
        painter.end()


class DirectionOptionCard(QFrame):
    """Clickable card combining a radio button, title, description, and visual diagram."""

    selected = pyqtSignal(str)

    def __init__(self, mode, title, subtitle, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.setFrameShape(getattr(QFrame, 'Shape', QFrame).StyledPanel)
        self.setCursor(getattr(Qt, 'CursorShape', Qt).PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(3)

        header = QHBoxLayout()
        header.setSpacing(6)
        self.radio = QRadioButton(title, self)
        font = self.radio.font()
        font.setBold(True)
        self.radio.setFont(font)
        header.addWidget(self.radio)
        header.addStretch(1)
        layout.addLayout(header)

        self.subtitle_label = QLabel(subtitle, self)
        self.subtitle_label.setWordWrap(True)
        sub_font = self.subtitle_label.font()
        sub_font.setPointSize(max(7, sub_font.pointSize() - 1))
        self.subtitle_label.setFont(sub_font)
        layout.addWidget(self.subtitle_label)

        self.diagram = DirectionDiagramCanvas(mode, self)
        layout.addWidget(self.diagram)

        self.radio.toggled.connect(self._on_toggled)
        self._update_style(False)

    def _on_toggled(self, checked):
        self.diagram.setSelected(checked)
        self._update_style(checked)
        if checked:
            self.selected.emit(self.mode)

    def setChecked(self, checked):
        self.radio.setChecked(bool(checked))

    def isChecked(self):
        return self.radio.isChecked()

    def mousePressEvent(self, event):
        self.radio.setChecked(True)
        super().mousePressEvent(event)

    def _update_style(self, checked):
        if checked:
            self.setStyleSheet(
                'DirectionOptionCard { border: 1.5px solid palette(highlight); '
                'border-radius: 5px; background-color: palette(base); }'
            )
        else:
            self.setStyleSheet(
                'DirectionOptionCard { border: 1px solid palette(mid); '
                'border-radius: 5px; }'
            )
