from __future__ import annotations

# Standard Library Imports.
from logging import Logger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen

# First Party Imports.
from gui.charts.base.metric_chart import ChartLine, MetricChart
from gui.charts.base.plot_frame import PlotFrame
from gui.theme import Theme
from models.trends.enums import ChartMetric, MetricKind, MetricUnit, ValueTransform
from models.trends.metric_point import MetricPoint


class MetricLineChart(MetricChart):
    """Line chart of any y metric over any x metric: time (periods, buckets, dates) or a measured value.

    Attributes:
        MARKER_LIMIT (ClassVar[int]): The number of points of a series above which its markers are not drawn.
        HOVER_DISTANCE (ClassVar[float]): How close the mouse must be to a point of a numeric x axis, in pixels.
        side_axes (Dict[int, Tuple[PlotFrame, List[float], float]]): The frame, values and step of each other value
            axis than the left one, by place (1 right of the plot, 2 outer left, 3 outer right), of the latest frame.

    Notes:
        - The x spacing follows the real time (a half-year report sits six months after the previous quarter) or
          the real values.
        - The forecast is dashed, with hollow markers, after a vertical line at the latest observation.
        - A rank axis is inverted (1 at the top): with the rank transform, the chart is a bump chart.
        - Hovering a time axis shows a crosshair and every series value at the nearest x value.
        - Several y metrics of up to four units share the chart: the metrics of the unit of the y metric on the left
          axis, those of each other unit on an axis of its own scale (zoomed like the left one), right of the plot,
          then outside the left and right axes, each value written in its unit.
        - A series drawn as dots (estimates, indicators stated at a date) has no line, and a series with a gap
          (company indicators) breaks its line where two points are farther apart than it.
    """

    MARKER_LIMIT: ClassVar[int] = 40
    HOVER_DISTANCE: ClassVar[float] = 24.0

    def __init__(self, theme: Theme, logger: Optional[Logger] = None) -> None:
        """Build an empty line chart.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The chart logger.
        """
        super().__init__(theme, logger)
        self.side_axes: Dict[int, Tuple[PlotFrame, List[float], float]] = {}

    ############################
    # Internal Helpers Methods #
    ############################

    def _is_time(self) -> bool:
        """Tell whether the x axis counts time.

        Returns:
            bool: Whether the x metric is a time metric.
        """
        return self.axes is not None and self.axes.x.kind is MetricKind.TIME

    def _points(self) -> List[MetricPoint]:
        """Get every visible point.

        Returns:
            List[MetricPoint]: The points of the visible series.
        """
        return [point for series, _, _, _ in self._visible() for point in series.points]

    def _unit_points(self, unit: MetricUnit) -> List[MetricPoint]:
        """Get the points of the series of one value axis.

        Args:
            unit (MetricUnit): The unit of the axis.

        Returns:
            List[MetricPoint]: The points of the visible series of that unit, of every series of it when they are all
                hidden.
        """
        lines = [line for line in self.lines if self._line_unit(line) is unit]
        shown = {id(line) for line in self._visible()}
        visible = [point for line in lines if id(line) in shown for point in line[0].points]
        return visible or [point for line in lines for point in line[0].points]

    def _side_frame(
        self, plot: QRectF, left: PlotFrame, full_y: Tuple[float, float], unit: MetricUnit
    ) -> Optional[Tuple[PlotFrame, List[float], float]]:
        """Fit the series of another value axis in the plot, zoomed like the left axis.

        Args:
            plot (QRectF): The plot area.
            left (PlotFrame): The frame of the left axis.
            full_y (Tuple[float, float]): The full range of the left axis, before the zoom.
            unit (MetricUnit): The unit of the axis.

        Returns:
            Optional[Tuple[PlotFrame, List[float], float]]: Its frame, values and step, `None` without point.
        """
        points = self._unit_points(unit)
        if not points:
            return None
        ys = [point.y for point in points]
        low, high, step = self.scale.linear(min(ys), max(ys), include_zero=min(ys) >= 0)
        span = (full_y[1] - full_y[0]) or 1.0
        start, end = (left.y_low - full_y[0]) / span, (left.y_high - full_y[0]) / span
        shown = (low + start * (high - low), low + end * (high - low))
        if shown == (low, high):
            ticks = self.scale.ticks(low, high, step)
        else:
            nice_low, nice_high, step = self.scale.linear(shown[0], shown[1], include_zero=False)
            margin = step * 1e-6
            ticks = [
                value
                for value in self.scale.ticks(nice_low, nice_high, step)
                if shown[0] - margin <= value <= shown[1] + margin
            ]
        return PlotFrame(plot, (left.x_low, left.x_high), shown), ticks, step

    def _frame_of(self, frame: PlotFrame, line: ChartLine) -> PlotFrame:
        """Get the frame a series is drawn in.

        Args:
            frame (PlotFrame): The frame of the left axis.
            line (ChartLine): The series.

        Returns:
            PlotFrame: The frame of the value axis of its unit, the left one for the unit of the y metric.
        """
        units = self._units()
        unit = self._line_unit(line)
        slot = units.index(unit) if unit in units else 0
        return self.side_axes[slot][0] if slot in self.side_axes else frame

    def _frame(self, plot: QRectF) -> Tuple[PlotFrame, List[float], Optional[float]]:
        """Fit the visible points in the plot: the left axis, and each other value axis (`side_axes`).

        Args:
            plot (QRectF): The plot area.

        Returns:
            Tuple[PlotFrame, List[float], Optional[float]]: The frame, the y grid values and the y step of the left
                axis.
        """
        points = self._points() or [point for series, _, _, _ in self.lines for point in series.points]
        xs = [point.x for point in points]
        ys = [point.y for point in self._unit_points(self._y_unit())] or [point.y for point in points]
        x_low, x_high = min(xs), max(xs)
        if not self._is_time():
            x_low, x_high, _ = self.scale.linear(x_low, x_high, include_zero=False)
        elif x_low == x_high:
            x_low, x_high = x_low - 1, x_high + 1
        full_x = (x_low, x_high)
        shown_x = self.zoom.x_range(x_low, x_high)
        if self._y_unit() is MetricUnit.RANK:
            highest = max(max(ys), 2.0)
            step = 1.0 if highest <= 10 else self.scale.linear(1, highest)[2]
            ticks = [1.0, *[value for value in self.scale.ticks(0, highest, step) if value >= step]]
            full_y = (0.5, highest + 0.5)
            shown_y = self.zoom.y_range(*full_y)
            visible = [value for value in ticks if shown_y[0] <= value <= shown_y[1]]
            frame = PlotFrame(plot, shown_x, shown_y, invert_y=True)
            self.zoom.set_frame(frame, full_x, full_y)
            self.side_axes = {}
            return frame, visible, step
        low, high, step = self.scale.linear(min(ys), max(ys), include_zero=min(ys) >= 0)
        shown_low, shown_high, ticks, step = self._zoomed_y(low, high, self.scale.ticks(low, high, step), step)
        frame = PlotFrame(plot, shown_x, (shown_low, shown_high))
        self.zoom.set_frame(frame, full_x, (low, high))
        self.side_axes = {}
        for slot, unit in enumerate(self._units()[1:4], start=1):
            side = self._side_frame(plot, frame, (low, high), unit)
            if side is not None:
                self.side_axes[slot] = side
        return frame, ticks, step

    def _axis_title(self, unit: MetricUnit, rate: Optional[str]) -> str:
        """Title a value axis after the metrics drawn on it.

        Args:
            unit (MetricUnit): The unit of the axis.
            rate (Optional[str]): What the rate of change is per, `None` for the values.

        Returns:
            str: The title of the metric, or the names of the metrics of the axis (e.g. `Catalogue size, Publishers`),
                empty for an axis without metric.
        """
        if self.axes is None:
            return ""
        axes = self.axes
        metrics: List[ChartMetric] = [
            metric for metric in (axes.y, *axes.extra_y) if (axes.transform.unit or metric.unit) is unit
        ]
        if not metrics:
            return ""
        if len(metrics) == 1:
            title = self.labels.axis_title(metrics[0], axes.scope, axes.transform, rate)
        else:
            names = ", ".join(self.labels.metric_label(metric, axes.scope) for metric in metrics)
            suffix = self.labels.UNIT_SUFFIXES.get(axes.transform.unit or metrics[0].unit)
            title = f"{names} ({suffix})" if suffix else names
            title = f"Change per {rate} of: {title}" if rate is not None else title
        currency = self._currency(unit) if unit is MetricUnit.MONEY else None
        return f"{title} ({currency})" if currency else title

    def _x_values(self) -> List[Tuple[float, str]]:
        """Get the x values of a time axis and their labels.

        Returns:
            List[Tuple[float, str]]: Each distinct x value of the visible points, with the name of its point.
        """
        if self.axes is None:
            return []
        names: Dict[float, str] = {}
        for point in self._points():
            names.setdefault(round(point.x, 6), self.formatter.x_label(self.axes.x, point.x, point.label))
        return list(names.items())

    def _paint_x_axis(self, painter: QPainter, frame: PlotFrame) -> None:
        """Paint the x values: the moments of a time axis, the grid values of a numeric one.

        Args:
            painter (QPainter): The painter.
            frame (PlotFrame): The plot frame.
        """
        if self.axes is None:
            return
        if self._is_time():
            self._paint_x_values(painter, frame, self._x_values())
            return
        step = self.scale.linear(frame.x_low, frame.x_high, include_zero=False)[2]
        values = [
            (value, self.formatter.value(self.axes.x.unit, value, self._currency(), step))
            for value in self.scale.ticks(frame.x_low, frame.x_high, step)
        ]
        self._paint_x_values(painter, frame, values, grid=True)

    def _paint_marks(self, painter: QPainter, frame: PlotFrame) -> None:
        """Paint the methodology changes and the start of the forecast.

        Args:
            painter (QPainter): The painter.
            frame (PlotFrame): The plot frame.
        """
        top, bottom = frame.area.top(), frame.area.bottom()
        painter.setPen(QPen(QColor(self.theme.WARNING), 1, Qt.PenStyle.DashLine))
        for value in self.breaks:
            if frame.x_low <= value <= frame.x_high:
                x = frame.map_x(value)
                painter.drawLine(QPointF(x, top), QPointF(x, bottom))
                painter.drawText(QRectF(x + 4, top, 160, 16), Qt.AlignmentFlag.AlignLeft, "methodology change")
        forecast = any(point.projected for point in self._points())
        if forecast and self.last_actual is not None:
            x = frame.map_x(self.last_actual)
            painter.setPen(QPen(QColor(self.theme.TEXT_MUTED), 1, Qt.PenStyle.DotLine))
            painter.drawLine(QPointF(x, top), QPointF(x, bottom))
            painter.drawText(QRectF(x + 4, top + 16, 120, 16), Qt.AlignmentFlag.AlignLeft, "forecast →")

    def _paint_series(self, painter: QPainter, frame: PlotFrame, line: ChartLine) -> None:
        """Paint a series: its observed points joined by a line, its forecast dashed.

        Args:
            painter (QPainter): The painter.
            frame (PlotFrame): The plot frame.
            line (ChartLine): The series.
        """
        series, _, color, style = line
        frame = self._frame_of(frame, line)
        points = sorted(series.points, key=lambda point: point.x) if not self._is_time() else series.points
        shown = QColor(color)
        shown.setAlpha(255 if self._lit(line) else 55)
        markers = len(points) <= self.MARKER_LIMIT or series.dots
        width = 3 if self.highlighted is not None and self._lit(line) else 2
        previous: Optional[QPointF] = None
        previous_x: Optional[float] = None
        for point in points:
            position = frame.map(point.x, point.y)
            joined = not series.dots and (
                series.gap is None or previous_x is None or point.x - previous_x <= series.gap
            )
            if previous is not None and joined:
                pen_style = Qt.PenStyle.DashLine if point.projected else style
                painter.setPen(QPen(shown, width, pen_style))
                painter.drawLine(previous, position)
            previous_x = point.x
            if markers or point.projected:
                painter.setPen(QPen(shown, 1.5))
                painter.setBrush(QColor(self.theme.SURFACE) if point.projected else shown)
                painter.drawEllipse(position, 3, 3)
            previous = position
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _nearest_x(self, frame: PlotFrame) -> Optional[float]:
        """Find the x value of the visible points nearest to the mouse.

        Args:
            frame (PlotFrame): The plot frame.

        Returns:
            Optional[float]: The x value, `None` when the mouse is outside the plot.
        """
        if self.hover is None or not frame.area.adjusted(-4, -4, 4, 4).contains(self.hover):
            return None
        xs = {round(point.x, 6) for point in self._points()}
        hover = self.hover
        return min(xs, key=lambda x: abs(frame.map_x(x) - hover.x()), default=None)

    def _paint_crosshair(self, painter: QPainter, frame: PlotFrame) -> None:
        """Paint a vertical line at the x value nearest to the mouse, and the points on it.

        Args:
            painter (QPainter): The painter.
            frame (PlotFrame): The plot frame.
        """
        nearest = self._nearest_x(frame) if self._is_time() else None
        if nearest is None:
            return
        x = frame.map_x(nearest)
        painter.setPen(QPen(QColor(self.theme.TEXT_MUTED), 1))
        painter.drawLine(QPointF(x, frame.area.top()), QPointF(x, frame.area.bottom()))
        for line in self._visible():
            series, _, color, _ = line
            line_frame = self._frame_of(frame, line)
            for point in series.points:
                if round(point.x, 6) == nearest:
                    painter.setPen(QPen(QColor(self.theme.SURFACE), 2))
                    painter.setBrush(color)
                    painter.drawEllipse(line_frame.map(point.x, point.y), 5, 5)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _value(self, value: float, unit: Optional[MetricUnit] = None, currency: Optional[str] = None) -> str:
        """Write a y value with its unit.

        Args:
            value (float): The value.
            unit (Optional[MetricUnit]): The unit of the value, that of the y metric by default.
            currency (Optional[str]): The currency of its series, that of every amount shown by default.

        Returns:
            str: The written value.
        """
        return self.formatter.value(unit or self._y_unit(), value, currency or self._currency())

    def _paint_plot(self, painter: QPainter, plot: QRectF) -> None:
        """Paint the grid, the axes, the marks, the series and the crosshair.

        Args:
            painter (QPainter): The painter.
            plot (QRectF): The plot area.
        """
        if self.axes is None:
            return
        frame, ticks, step = self._frame(plot)
        self._paint_y_grid(painter, frame, ticks, self._y_unit(), step)
        self._paint_x_axis(painter, frame)
        x_title = "" if self._is_time() else self.labels.axis_title(self.axes.x, self.axes.scope)
        rate = (
            ("year" if self._is_time() else self.labels.metric_label(self.axes.x, self.axes.scope).lower())
            if self.axes.derivative
            else None
        )
        units = self._units()
        y_title = self._axis_title(units[0], rate)
        side_titles: Dict[int, str] = {}
        for slot, (side_frame, side_ticks, side_step) in self.side_axes.items():
            self._paint_side_values(painter, side_frame, side_ticks, units[slot], side_step, slot)
            side_titles[slot] = self._axis_title(units[slot], rate)
        self._paint_titles(painter, plot, x_title, y_title, side_titles)
        painter.save()
        painter.setClipRect(plot if self.zoom.is_zoomed() else plot.adjusted(-6, -6, 6, 6))
        self._paint_marks(painter, frame)
        for line in self._visible():
            if self.highlighted is None or not self._lit(line):
                self._paint_series(painter, frame, line)
        for line in self._visible():
            if self.highlighted is not None and self._lit(line):
                self._paint_series(painter, frame, line)
        self._paint_crosshair(painter, frame)
        painter.restore()

    def _tooltip(self, position: QPointF) -> Optional[str]:
        """Describe the series values at the x value nearest to the mouse, or the point under it.

        Args:
            position (QPointF): The mouse position.

        Returns:
            Optional[str]: The tooltip, `None` away from the data.
        """
        if self.axes is None or not self._has_data():
            return None
        if self.plot_area.isEmpty():
            return None
        frame = self._frame(self.plot_area)[0]
        self.hover = position
        axes = self.axes
        if self._is_time():
            nearest = self._nearest_x(frame)
            if nearest is None:
                return None
            rows: List[Tuple[float, str]] = []
            name = ""
            for line in self._visible():
                series, label, _, _ = line
                for point in series.points:
                    if round(point.x, 6) == nearest:
                        name = self.formatter.x_label(axes.x, point.x, point.label)
                        forecast = " (forecast)" if point.projected else ""
                        value = self._value(point.y, self._line_unit(line), series.currency)
                        rows.append((point.y, f"{label}: {value}{forecast}"))
            ascending = self._y_unit() is MetricUnit.RANK
            ordered = [text for _, text in sorted(rows, key=lambda row: row[0], reverse=not ascending)]
            return "\n".join([name, *ordered]) if ordered else None
        candidates = [
            (
                abs(self._frame_of(frame, line).map(point.x, point.y).x() - position.x())
                + abs(self._frame_of(frame, line).map(point.x, point.y).y() - position.y()),
                line,
                point,
            )
            for line in self._visible()
            for point in line[0].points
        ]
        if not candidates:
            return None
        distance, line, point = min(candidates, key=lambda candidate: candidate[0])
        if distance > self.HOVER_DISTANCE:
            return None
        x_name = self.labels.metric_label(axes.x, axes.scope)
        y_name = self.labels.metric_label(line[0].metric or axes.y, axes.scope)
        x_value = self.formatter.value(axes.x.unit, point.x, self._currency())
        when = f" ({point.label})" if point.label else ""
        y_value = self._value(point.y, self._line_unit(line), line[0].currency)
        return f"{line[1]}{when}\n{x_name}: {x_value}\n{y_name}: {y_value}"

    ############################
    # Publicly Exposed Methods #
    ############################

    def is_rank(self) -> bool:
        """Tell whether the chart shows ranks (an inverted y axis).

        Returns:
            bool: Whether the values are ranks (their rate of change is not inverted).
        """
        return self.axes is not None and self.axes.transform is ValueTransform.RANK and not self.axes.derivative
