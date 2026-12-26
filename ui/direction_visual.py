# -*- coding: utf-8 -*-
"""Custom QPainter visual diagrams for Path Sorting options."""

from qgis.PyQt.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import QBrush, QColor, QFont, QPainter, QPen, QPolygonF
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

        cap_round = getattr(Qt, 'PenCapStyle', Qt).RoundCap
        line_pen = QPen(accent_color, 2.4)
        line_pen.setCapStyle(cap_round)
        painter.setPen(line_pen)
        painter.drawLine(QPointF(left_x, line_y), QPointF(right_x, line_y))

        arrow_positions = [
            left_x + (right_x - left_x) * 0.42,
            left_x + (right_x - left_x) * 0.72,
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

        node_x = right_x if self.mode == DirectionMode.TOWARDS_POINT else left_x
        painter.setBrush(QBrush(point_fill))
        painter.setPen(QPen(QColor('#ffffff'), 1.6))
        painter.drawEllipse(QPointF(node_x, line_y), 6.0, 6.0)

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


class OptionVisualDiagram(QWidget):
    """Compact visual guide diagram explaining panel options."""

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        if kind == 'propagate':
            self.setMinimumSize(134, 40)
            self.setMaximumSize(148, 44)
        else:
            self.setMinimumSize(118, 28)
            self.setMaximumSize(132, 30)

    def sizeHint(self):
        if self.kind == 'propagate':
            return QSize(140, 42)
        return QSize(124, 28)

    def _draw_arrow(self, painter, tip_x, y, color, size=4.0, reverse=False):
        painter.setBrush(QBrush(color))
        painter.setPen(QPen(pen_style('NoPen')))
        if reverse:
            poly = QPolygonF([
                QPointF(tip_x - size, y),
                QPointF(tip_x + size, y - size * 0.85),
                QPointF(tip_x + size, y + size * 0.85),
            ])
        else:
            poly = QPolygonF([
                QPointF(tip_x + size, y),
                QPointF(tip_x - size, y - size * 0.85),
                QPointF(tip_x - size, y + size * 0.85),
            ])
        painter.drawPolygon(poly)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(antialiasing_hint(), True)

        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        palette = self.palette()
        muted = palette.mid().color()
        teal = QColor('#0b7285')
        orange = QColor('#d9480f')
        yellow = QColor('#f59f00')
        green = QColor('#2b8a3e')
        text_color = palette.windowText().color()

        mid_y = rect.center().y()
        font = QFont(self.font())
        font.setPointSize(max(6, font.pointSize() - 2))
        painter.setFont(font)
        align_flags = getattr(Qt, 'AlignmentFlag', Qt)

        if self.kind == 'selected_only':
            painter.setPen(QPen(muted, 1.8))
            painter.drawLine(QPointF(rect.left() + 4, mid_y - 6), QPointF(rect.center().x() - 4, mid_y - 6))
            painter.setPen(QPen(yellow, 3.2))
            painter.drawLine(QPointF(rect.left() + 4, mid_y + 6), QPointF(rect.center().x() - 4, mid_y + 6))
            painter.setBrush(QBrush(muted))
            painter.setPen(QPen(pen_style('NoPen')))
            painter.drawEllipse(QPointF(rect.center().x() + 14, mid_y - 6), 3.5, 3.5)
            painter.setBrush(QBrush(yellow))
            painter.setPen(QPen(orange, 1.2))
            painter.drawEllipse(QPointF(rect.center().x() + 14, mid_y + 6), 4.5, 4.5)
            painter.setPen(QPen(text_color))
            painter.drawText(QRectF(rect.center().x() + 22, rect.top(), 40, rect.height()),
                             align_flags.AlignVCenter, 'active')

        elif self.kind == 'tolerance':
            ep = QPointF(rect.center().x() + 6, mid_y)
            painter.setPen(QPen(teal, 2.2))
            painter.drawLine(QPointF(rect.left() + 6, mid_y), ep)
            dash_pen = QPen(orange, 1.3, pen_style('DashLine'))
            painter.setPen(dash_pen)
            painter.setBrush(QBrush(brush_style('NoBrush')))
            painter.drawEllipse(ep, 11, 11)
            painter.setBrush(QBrush(teal))
            painter.setPen(QPen(pen_style('NoPen')))
            painter.drawEllipse(ep, 2.8, 2.8)
            painter.setBrush(QBrush(orange))
            painter.drawEllipse(QPointF(ep.x() + 7, mid_y - 3), 3.8, 3.8)
            painter.setPen(QPen(text_color))
            painter.drawText(QRectF(ep.x() + 13, rect.top(), 34, rect.height()),
                             align_flags.AlignVCenter, 'd≤tol')

        elif self.kind == 'propagate':
            # Two-row comparison: OFF vs ON
            y_off = rect.top() + 9
            y_on = rect.bottom() - 9
            lbl_w = 24
            x0 = rect.left() + lbl_w + 6
            x1 = (x0 + rect.right() - 4) * 0.5
            x2 = rect.right() - 4

            painter.setPen(QPen(text_color))
            painter.drawText(QRectF(rect.left(), y_off - 7, lbl_w, 14), align_flags.AlignVCenter, 'OFF:')
            painter.drawText(QRectF(rect.left(), y_on - 7, lbl_w, 14), align_flags.AlignVCenter, 'ON:')

            # OFF row: line1 aligned ->, line2 opposite <-
            painter.setPen(QPen(teal, 1.8))
            painter.drawLine(QPointF(x0, y_off), QPointF(x1 - 2, y_off))
            self._draw_arrow(painter, (x0 + x1) * 0.5, y_off, teal, 3.2, reverse=False)
            painter.setPen(QPen(orange, 1.8))
            painter.drawLine(QPointF(x1 + 2, y_off), QPointF(x2, y_off))
            self._draw_arrow(painter, (x1 + x2) * 0.5, y_off, orange, 3.2, reverse=True)
            painter.setBrush(QBrush(orange))
            painter.setPen(QPen(QColor('#ffffff'), 1.0))
            painter.drawEllipse(QPointF(x0, y_off), 3.8, 3.8)

            # ON row: both aligned -> ->
            painter.setPen(QPen(teal, 1.8))
            painter.drawLine(QPointF(x0, y_on), QPointF(x1 - 2, y_on))
            painter.drawLine(QPointF(x1 + 2, y_on), QPointF(x2, y_on))
            self._draw_arrow(painter, (x0 + x1) * 0.5, y_on, teal, 3.2, reverse=False)
            self._draw_arrow(painter, (x1 + x2) * 0.5, y_on, teal, 3.2, reverse=False)
            painter.setBrush(QBrush(orange))
            painter.setPen(QPen(QColor('#ffffff'), 1.0))
            painter.drawEllipse(QPointF(x0, y_on), 3.8, 3.8)
            painter.setBrush(QBrush(teal))
            painter.drawEllipse(QPointF(x1, y_on), 2.3, 2.3)

        elif self.kind == 'arrows':
            x0 = rect.left() + 6
            x1 = rect.right() - 6
            painter.setPen(QPen(teal, 2.2))
            painter.drawLine(QPointF(x0, mid_y), QPointF(x1, mid_y))
            for frac in (0.28, 0.55, 0.82):
                self._draw_arrow(painter, x0 + (x1 - x0) * frac, mid_y, orange, 4.2)

        elif self.kind == 'backup':
            painter.setPen(QPen(green, 1.4))
            painter.setBrush(QBrush(QColor(43, 138, 62, 28)))
            box1 = QRectF(rect.left() + 4, mid_y - 8, 36, 16)
            box2 = QRectF(rect.right() - 46, mid_y - 8, 42, 16)
            painter.drawRoundedRect(box1, 3, 3)
            painter.drawRoundedRect(box2, 3, 3)
            painter.setPen(QPen(text_color))
            painter.drawText(box1, align_flags.AlignCenter, 'layer')
            painter.drawText(box2, align_flags.AlignCenter, '.gpkg')
            painter.setPen(QPen(green, 1.8))
            painter.drawLine(QPointF(box1.right() + 3, mid_y), QPointF(box2.left() - 6, mid_y))
            self._draw_arrow(painter, box2.left() - 6, mid_y, green, 3.2)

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
