from __future__ import annotations

# Standard Library Imports.
import math
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPaintEvent, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

# First Party Imports.
from scripts.research.regulation_paper.gui.style.look import StudyTheme
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_bar import EvidenceBar


class EvidenceChart(QWidget):
    """Draw the evidence of a claim: dated series as lines, or values as horizontal bars.

    Lines carry the dated events and the paper's reference.

    Attributes:
        FALLBACK_COLORS (ClassVar[List[str]]): The colours of the series that measure no provider.
        EVENT_COLOR (ClassVar[str]): The colour of the event lines.
        REFERENCE_COLOR (ClassVar[str]): The colour of the paper's reference.
        BAR_HEIGHT (ClassVar[int]): The height of a bar row, in pixels.
        theme (StudyTheme): The study's colours and fonts.
        result (Optional[ClaimResult]): The result drawn, `None` for an empty chart.
        logger (Logger): The chart logger.
    """

    FALLBACK_COLORS: ClassVar[List[str]] = ["#4f8cff", "#d2a8ff", "#e3b341", "#56d4dd", "#ff7b72"]
    EVENT_COLOR: ClassVar[str] = "#8b949e"
    REFERENCE_COLOR: ClassVar[str] = "#f85149"
    BAR_HEIGHT: ClassVar[int] = 26

    def __init__(self, theme: StudyTheme, parent: Optional[QWidget] = None, logger: Optional[Logger] = None) -> None:
        """Initialize the chart, empty.

        Args:
            theme (StudyTheme): The study's colours and fonts.
            parent (Optional[QWidget]): The parent widget.
            logger (Optional[Logger]): The chart logger.
        """
        super().__init__(parent)
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.result: Optional[ClaimResult] = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(0)

    ############################
    # Internal Helpers Methods #
    ############################

    def _color(self, position: int, provider_color: Optional[QColor]) -> QColor:
        """Get the colour of a series or a bar.

        Args:
            position (int): Its position.
            provider_color (Optional[QColor]): Its provider's colour, if it measures a provider.

        Returns:
            QColor: Its colour.
        """
        self.logger.debug("Get the colour of a series or a bar (position=%s).", position)
        return provider_color if provider_color else QColor(self.FALLBACK_COLORS[position % len(self.FALLBACK_COLORS)])

    def _step(self, span: float) -> float:
        """Get a round step dividing a span into about five.

        Args:
            span (float): The span.

        Returns:
            float: The step: 1, 2 or 5 times a power of ten.
        """
        self.logger.debug("Get a round step dividing a span into about five (span=%s).", span)
        if span <= 0:
            return 1.0
        raw = span / 5
        power = 10 ** math.floor(math.log10(raw))
        return next(power * factor for factor in (1, 2, 5, 10) if power * factor >= raw)

    def _format(self, value: float, unit: str) -> str:
        """Write a value of the chart's unit.

        Args:
            value (float): The value.
            unit (str): The chart's unit.

        Returns:
            str: The value, with its unit.
        """
        self.logger.debug("Write a value of the chart's unit (value=%s, unit=%s).", value, unit)
        if unit.startswith("$"):
            return f"${value:.3f}" if abs(value) < 0.1 else f"${value:,.2f}"
        if unit.startswith("%"):
            return f"{value:.2f}%" if abs(value) < 1 else f"{value:,.0f}%"
        return f"{value:,.0f}"

    def _day(self, day: date) -> float:
        """Place a day on the time axis.

        Args:
            day (date): The day.

        Returns:
            float: Its ordinal.
        """
        self.logger.debug("Place a day on the time axis (day=%s).", day)
        return float(day.toordinal())

    def _legend(self, painter: QPainter, entries: List[Tuple[str, QColor, bool]], top: float) -> float:
        """Draw the legend, wrapping its entries.

        Args:
            painter (QPainter): The painter.
            entries (List[Tuple[str, QColor, bool]]): The label, colour and dashed state of each entry.
            top (float): Where it starts.

        Returns:
            float: Where it ends.
        """
        self.logger.debug("Draw the legend, wrapping its entries (entries=%d, top=%s).", len(entries), top)
        metrics = QFontMetrics(painter.font())
        x, y, line = 12.0, top, metrics.height() + 6
        for label, color, dashed in entries:
            width = 22 + metrics.horizontalAdvance(label) + 18
            if x + width > self.width() - 12 and x > 12:
                x, y = 12.0, y + line
            pen = QPen(color, 2.5, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(x, y + line / 2), QPointF(x + 16, y + line / 2))
            painter.setPen(QColor(self.theme.TEXT))
            painter.drawText(QRectF(x + 22, y, width, line), Qt.AlignmentFlag.AlignVCenter, label)
            x += width
        return y + line

    def _paint_lines(self, painter: QPainter, result: ClaimResult) -> None:
        """Draw dated series, the events and the reference.

        Args:
            painter (QPainter): The painter.
            result (ClaimResult): The result drawn.
        """
        self.logger.debug("Draw dated series, the events and the reference.")
        series = [one for one in result.series if one.points]
        if not series:
            return
        colors = [
            self._color(position, self.theme.provider_color(one.provider) if one.provider else None)
            for position, one in enumerate(series)
        ]
        legend_bottom = self._legend(painter, [(s.label, c, s.dashed) for s, c in zip(series, colors, strict=True)], 8)
        days = [self._day(day) for one in series for day, _ in one.points]
        days += [self._day(marker.day) for marker in result.events]
        values = [value for one in series for _, value in one.points]
        if result.reference is not None:
            values.append(result.reference)
        low, high = min(0.0, min(values)), max(values) * 1.12 or 1.0
        step = self._step(high - low)
        high = math.ceil(high / step) * step
        first, last = min(days), max(days)
        last = last if last > first else first + 1
        metrics = QFontMetrics(painter.font())
        left = 14 + max(metrics.horizontalAdvance(self._format(v, result.unit)) for v in (low, high))
        plot = QRectF(left, legend_bottom + 8, self.width() - left - 18, self.height() - legend_bottom - 40)

        def place(day: float, value: float) -> QPointF:
            x = plot.left() + (day - first) / (last - first) * plot.width()
            y = plot.bottom() - (value - low) / (high - low) * plot.height()
            return QPointF(x, y)

        grid, muted = QColor(self.theme.BORDER), QColor(self.theme.TEXT_MUTED)
        tick = low
        while tick <= high + step / 2:
            y = place(first, tick).y()
            painter.setPen(QPen(grid, 1))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(muted)
            label_rect = QRectF(0, y - 8, left - 8, 16)
            painter.drawText(
                label_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._format(tick, result.unit)
            )
            tick += step
        first_year, last_year = date.fromordinal(int(first)).year, date.fromordinal(int(last)).year
        every = max(1, math.ceil((last_year - first_year + 1) / 10))
        for year in range(first_year, last_year + 1, every):
            x = place(self._day(date(year, 1, 1)), low).x()
            if plot.left() - 1 <= x <= plot.right() + 1:
                painter.setPen(muted)
                painter.drawText(QRectF(x - 24, plot.bottom() + 6, 48, 16), Qt.AlignmentFlag.AlignCenter, str(year))
        for marker in result.events:
            x = place(self._day(marker.day), low).x()
            painter.setPen(QPen(QColor(self.EVENT_COLOR), 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
            painter.save()
            painter.translate(x - 4, plot.top() + 4)
            painter.rotate(90)
            painter.setPen(QColor(self.EVENT_COLOR))
            painter.drawText(QRectF(0, -14, plot.height() - 8, 14), Qt.AlignmentFlag.AlignLeft, marker.label)
            painter.restore()
        if result.reference is not None:
            y = place(first, result.reference).y()
            painter.setPen(QPen(QColor(self.REFERENCE_COLOR), 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            painter.setPen(QColor(self.REFERENCE_COLOR))
            painter.drawText(
                QRectF(plot.left(), y - 18, plot.width() - 4, 16), Qt.AlignmentFlag.AlignRight, result.reference_label
            )
        for one, color in zip(series, colors, strict=True):
            pen = QPen(color, 2.4, Qt.PenStyle.DashLine if one.dashed else Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            path = QPainterPath(place(self._day(one.points[0][0]), one.points[0][1]))
            for day, value in one.points[1:]:
                path.lineTo(place(self._day(day), value))
            painter.drawPath(path)
            if len(one.points) <= 12:
                painter.setBrush(color)
                for day, value in one.points:
                    painter.drawEllipse(place(self._day(day), value), 3.5, 3.5)
                painter.setBrush(Qt.BrushStyle.NoBrush)
            day, value = one.points[-1]
            end = place(self._day(day), value)
            painter.setPen(color)
            painter.drawText(
                QRectF(end.x() - 70, end.y() - 20, 66, 16),
                Qt.AlignmentFlag.AlignRight,
                self._format(value, result.unit),
            )

    def _paint_bars(self, painter: QPainter, result: ClaimResult) -> None:
        """Draw horizontal bars and the reference.

        Args:
            painter (QPainter): The painter.
            result (ClaimResult): The result drawn.
        """
        self.logger.debug("Draw horizontal bars and the reference.")
        bars: List[EvidenceBar] = result.bars
        metrics = QFontMetrics(painter.font())
        label_width = min(self.width() * 0.34, max(metrics.horizontalAdvance(bar.label) for bar in bars) + 16)
        note_width = min(self.width() * 0.32, max(metrics.horizontalAdvance(bar.note) for bar in bars) + 80)
        values = [bar.value for bar in bars] + ([result.reference] if result.reference is not None else [])
        high, low = max(max(values), 0.0) or 1.0, min(min(values), 0.0)
        plot = QRectF(label_width, 14, self.width() - label_width - note_width, len(bars) * self.BAR_HEIGHT)

        def place(value: float) -> float:
            return plot.left() + (value - low) / (high - low) * plot.width()

        zero = place(0.0)
        for position, bar in enumerate(bars):
            top = plot.top() + position * self.BAR_HEIGHT
            color = self._color(position, self.theme.provider_color(bar.provider) if bar.provider else None)
            painter.setPen(QColor(self.theme.TEXT))
            text = metrics.elidedText(bar.label, Qt.TextElideMode.ElideRight, int(label_width - 12))
            painter.drawText(
                QRectF(4, top, label_width - 12, self.BAR_HEIGHT),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                text,
            )
            end = place(bar.value)
            rect = QRectF(min(zero, end), top + 5, max(abs(end - zero), 1.5), self.BAR_HEIGHT - 10)
            fill = QColor(color)
            fill.setAlpha(200)
            painter.fillRect(rect, fill)
            painter.setPen(QColor(self.theme.TEXT))
            value_text = self._format(bar.value, result.unit)
            painter.drawText(
                QRectF(rect.right() + 6, top, 90, self.BAR_HEIGHT), Qt.AlignmentFlag.AlignVCenter, value_text
            )
            if bar.note:
                painter.setPen(QColor(self.theme.TEXT_MUTED))
                left = rect.right() + 12 + metrics.horizontalAdvance(value_text)
                note = metrics.elidedText(bar.note, Qt.TextElideMode.ElideRight, int(self.width() - left - 8))
                painter.drawText(
                    QRectF(left, top, self.width() - left - 8, self.BAR_HEIGHT), Qt.AlignmentFlag.AlignVCenter, note
                )
        if result.reference is not None:
            x = place(result.reference)
            painter.setPen(QPen(QColor(self.REFERENCE_COLOR), 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, plot.top() - 4), QPointF(x, plot.bottom() + 4))
            painter.setPen(QColor(self.REFERENCE_COLOR))
            painter.drawText(
                QRectF(x - 80, plot.bottom() + 6, 160, 16), Qt.AlignmentFlag.AlignCenter, result.reference_label
            )

    ############################
    # Publicly Exposed Methods #
    ############################

    def paintEvent(self, event: Optional[QPaintEvent]) -> None:
        """Draw the chart.

        Args:
            event (Optional[QPaintEvent]): The paint event.
        """
        self.logger.info("Draw the chart.")
        if self.result is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(painter.font())
        font.setPixelSize(self.theme.UI_FONT_SIZE)
        painter.setFont(font)
        painter.fillRect(self.rect(), QColor(self.theme.SURFACE))
        if self.result.bars:
            self._paint_bars(painter, self.result)
        else:
            self._paint_lines(painter, self.result)
        painter.end()

    def show_result(self, result: Optional[ClaimResult]) -> None:
        """Draw a result, or nothing.

        Args:
            result (Optional[ClaimResult]): The result, `None` to clear the chart.
        """
        self.logger.info("Draw a result, or nothing.")
        self.result = result if result is not None and (result.series or result.bars) else None
        if self.result is None:
            self.setFixedHeight(0)
        elif self.result.bars:
            self.setFixedHeight(len(self.result.bars) * self.BAR_HEIGHT + 48)
        else:
            self.setFixedHeight(340)
        self.update()
