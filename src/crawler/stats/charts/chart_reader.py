from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
import numpy
from numpy.typing import NDArray
from PyQt6.QtGui import QImage
from scipy import ndimage

# First Party Imports.
from models.cloud.enums import MarketPlayer
from models.stats.charts.chart_spec import ChartSpec
from models.stats.charts.enums import ChartKind

type Pixels = NDArray[numpy.int32]
type Readings = Dict[Tuple[str, MarketPlayer], float]


class ChartReader:
    """Measure the figures a chart draws, from the pixels of its image.

    Attributes:
        MAX_STROKE_RATIO (ClassVar[float]): How thick a line may look, in hundredths of the image height: thicker, it
            crosses another line and gives nothing.
        MIN_STROKE (ClassVar[float]): The thickness always allowed to a line, in pixels (small images).
        MAX_SPIKE (ClassVar[float]): How far a point may be from the median of its neighbours, in points of share: more,
            it is not the line (a logo of the same colour printed beside it).
        MAX_END_SPIKE (ClassVar[float]): How far the first or last point may be from its nearest neighbour.
        MAX_ROUNDNESS_GAP (ClassVar[float]): How much a bubble's width and height may differ: more, it touches another.
        MAX_SHARE (ClassVar[float]): The largest plausible share of a player, in percent.
        MAX_BAR_GAP (ClassVar[int]): The widest break inside a bar, in pixels (a letter printed over it): past it, what
            follows is not the bar.
        PIE_SAMPLES (ClassVar[int]): The points read around a pie.
        logger (Logger): The reader logger.

    Notes:
        - A pixel belongs to the closest colour of the chart, when close enough, so that two near colours stay apart
          (the two oranges of Amazon and Alibaba).
        - What cannot be measured gives nothing: a line hidden under another, or a bubble touching another, is a gap.
        - The calibration comes from `conf/stats/synergy-charts.yaml`. An image of another size is not read.
    """

    MAX_STROKE_RATIO: ClassVar[float] = 1.6
    MIN_STROKE: ClassVar[float] = 7.0
    MAX_SPIKE: ClassVar[float] = 1.5
    MAX_END_SPIKE: ClassVar[float] = 5.0
    MAX_ROUNDNESS_GAP: ClassVar[float] = 0.2
    MAX_SHARE: ClassVar[float] = 50.0
    MAX_BAR_GAP: ClassVar[int] = 14
    PIE_SAMPLES: ClassVar[int] = 1440

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the reader.

        Args:
            logger (Optional[Logger]): The reader logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _pixels(self, data: bytes) -> Optional[Pixels]:
        """Decode an image.

        Args:
            data (bytes): The image file.

        Returns:
            Optional[Pixels]: Its pixels (height, width, RGB), `None` when it cannot be decoded.
        """
        image = QImage.fromData(data)
        if image.isNull():
            self.logger.warning("A chart image of %d bytes cannot be decoded.", len(data))
            return None
        image = image.convertToFormat(QImage.Format.Format_RGB888)
        width, height, stride = image.width(), image.height(), image.bytesPerLine()
        raw = image.constBits()
        if raw is None:
            self.logger.warning("A chart image gives no pixel.")
            return None
        rows = numpy.frombuffer(raw.asstring(height * stride), numpy.uint8).reshape(height, stride)[:, : width * 3]
        self.logger.debug("Chart image decoded: %d x %d.", width, height)
        return rows.reshape(height, width, 3).astype(numpy.int32).copy()

    def _rgb(self, color: str) -> NDArray[numpy.int32]:
        """Turn a colour into its channels.

        Args:
            color (str): The colour, `#rrggbb`.

        Returns:
            NDArray[numpy.int32]: Its red, green and blue.
        """
        return numpy.array([int(color[index : index + 2], 16) for index in (1, 3, 5)], dtype=numpy.int32)

    def _labels(self, pixels: Pixels, spec: ChartSpec, players: List[MarketPlayer]) -> NDArray[numpy.int32]:
        """Give each pixel the position of its closest colour.

        Args:
            pixels (Pixels): The image.
            spec (ChartSpec): The chart.
            players (List[MarketPlayer]): The players, in the order of the positions.

        Returns:
            NDArray[numpy.int32]: The position per pixel, -1 when no colour is close enough.
        """
        distances = numpy.stack(
            [numpy.abs(pixels - self._rgb(spec.series[player])).sum(axis=2) for player in players], axis=2
        )
        labels = distances.argmin(axis=2).astype(numpy.int32)
        labels[distances.min(axis=2) > spec.tolerance] = -1
        return labels

    def _at(self, axis: List[Tuple[float, float]], pixel: float) -> float:
        """Read an axis.

        Args:
            axis (List[Tuple[float, float]]): Two points of the axis, as (value, pixel).
            pixel (float): The pixel.

        Returns:
            float: The value at that pixel.
        """
        (value_a, pixel_a), (value_b, pixel_b) = axis
        return value_a + (pixel - pixel_a) * (value_b - value_a) / (pixel_b - pixel_a)

    def _line(self, mask: NDArray[numpy.bool_], x: float, top: int, bottom: int, thickest: float) -> Optional[float]:
        """Find the row of a line at a column.

        Args:
            mask (NDArray[numpy.bool_]): The pixels of the line.
            x (float): The column.
            top (int): The first row of the plot.
            bottom (int): The last row of the plot.
            thickest (float): The thickest a line may look, in pixels.

        Returns:
            Optional[float]: The middle of the line, `None` when it is hidden or crosses another one.
        """
        center = round(x)
        found = numpy.flatnonzero(mask[top:bottom, max(center - 1, 0) : center + 2].any(axis=1))
        if not len(found):
            return None
        runs = numpy.split(found, numpy.flatnonzero(numpy.diff(found) > 1) + 1)
        longest = max(runs, key=len)
        if len(longest) > thickest:
            return None
        return float(longest.mean()) + top

    def _without_spikes(self, line: Dict[str, float], quarters: List[str]) -> Dict[str, float]:
        """Remove the points of a line far from their neighbours.

        Args:
            line (Dict[str, float]): The points, by quarter.
            quarters (List[str]): The quarters of the axis, in order.

        Returns:
            Dict[str, float]: The points kept.

        Notes:
            A point is compared with the median of the two quarters on each side, which a spike beside it does not move.
            A point at an end has neighbours on one side only, where a slope looks like a jump: it is only compared with
            its nearest neighbour, more loosely.
        """
        kept = dict(line)
        for index, quarter in enumerate(quarters):
            if quarter not in line:
                continue
            before = [line[other] for other in quarters[max(index - 2, 0) : index] if other in line]
            after = [line[other] for other in quarters[index + 1 : index + 3] if other in line]
            if before and after:
                far = abs(line[quarter] - float(numpy.median([*before, *after]))) > self.MAX_SPIKE
            else:
                nearest = before[-1:] or after[:1]
                far = bool(nearest) and abs(line[quarter] - nearest[0]) > self.MAX_END_SPIKE
            if far:
                self.logger.debug("Point of %s left out: %.1f, around it %s %s.", quarter, line[quarter], before, after)
                del kept[quarter]
        return kept

    def _trend(self, pixels: Pixels, spec: ChartSpec) -> Readings:
        """Read a line per player over a time axis.

        Args:
            pixels (Pixels): The image.
            spec (ChartSpec): The chart.

        Returns:
            Readings: The share of each player at each quarter where its line shows.
        """
        players = list(spec.series)
        labels = self._labels(pixels, spec, players)
        quarters = spec.quarters()
        left, right = spec.x_axis[0][1], spec.x_axis[1][1]
        rows = sorted(int(point[1]) for point in spec.y_axis)
        top, bottom = rows[0] - 12, min(rows[1] + 4, pixels.shape[0])
        thickest = spec.stroke if spec.stroke else max(self.MIN_STROKE, self.MAX_STROKE_RATIO * pixels.shape[0] / 100)
        found: Readings = {}
        for position, player in enumerate(players):
            mask = labels == position
            line: Dict[str, float] = {}
            for index, quarter in enumerate(quarters):
                x = left + (right - left) * index / max(len(quarters) - 1, 1)
                row = self._line(mask, x, top, bottom, thickest)
                if row is not None:
                    line[quarter] = self._at(spec.y_axis, row)
            kept = line if spec.periods else self._without_spikes(line, quarters)
            for quarter, value in kept.items():
                found[(quarter, player)] = value
        self.logger.debug("Trend chart %s: %d points of %d players.", spec.image, len(found), len(players))
        return found

    def _bars(self, pixels: Pixels, spec: ChartSpec) -> Readings:
        """Read a horizontal bar per player: its width, on a share axis or on a revenue axis.

        Args:
            pixels (Pixels): The image.
            spec (ChartSpec): The chart.

        Returns:
            Readings: The share of each player whose bar shows.
        """
        colors = list(dict.fromkeys(spec.series[player] for player in spec.rows))
        distances = numpy.stack([numpy.abs(pixels - self._rgb(color)).sum(axis=2) for color in colors], axis=2)
        labels = distances.argmin(axis=2)
        labels[distances.min(axis=2) > spec.tolerance] = -1
        scale = abs(spec.x_axis[1][0] - spec.x_axis[0][0]) / abs(spec.x_axis[1][1] - spec.x_axis[0][1])
        low = int(min(point[1] for point in spec.x_axis)) - 8
        found: Readings = {}
        for player, row in spec.rows.items():
            position = colors.index(spec.series[player])
            columns = low + numpy.flatnonzero((labels[row - 1 : row + 2, low:] == position).any(axis=0))
            if not len(columns):
                self.logger.debug("No bar of %s at row %d of %s.", player, row, spec.image)
                continue
            bar = numpy.split(columns, numpy.flatnonzero(numpy.diff(columns) > self.MAX_BAR_GAP) + 1)[0]
            value = (int(bar[-1]) - int(bar[0]) + 1) * scale
            if spec.market_bn is not None:
                value = value / (spec.market_bn * 1000) * 100
            found[(str(spec.period), player)] = value
        self.logger.debug("Bar chart %s: %d bars.", spec.image, len(found))
        return found

    def _bubbles(self, pixels: Pixels, spec: ChartSpec) -> Readings:
        """Read a bubble per player: the share is at its center.

        Args:
            pixels (Pixels): The image.
            spec (ChartSpec): The chart.

        Returns:
            Readings: The share of each player whose bubble stands alone.
        """
        found: Readings = {}
        for player, (x, y) in spec.seeds.items():
            close = numpy.abs(pixels - pixels[y, x]).sum(axis=2) <= spec.tolerance
            regions, _ = ndimage.label(close)
            rows, columns = numpy.nonzero(regions == regions[y, x])
            width, height = int(columns.max() - columns.min() + 1), int(rows.max() - rows.min() + 1)
            if abs(width - height) / max(width, height) > self.MAX_ROUNDNESS_GAP:
                self.logger.debug("The bubble of %s in %s touches another: left out.", player, spec.image)
                continue
            found[(str(spec.period), player)] = self._at(spec.x_axis, (columns.min() + columns.max()) / 2)
        self.logger.debug("Bubble chart %s: %d of %d bubbles.", spec.image, len(found), len(spec.seeds))
        return found

    def _closed(self, ring: NDArray[numpy.int32]) -> NDArray[numpy.int32]:
        """Give the unknown points around a pie the wedge on both their sides (a label printed over the wedge).

        Args:
            ring (NDArray[numpy.int32]): The position of the closest colour around the circle, -1 when none is close.

        Returns:
            NDArray[numpy.int32]: The ring, unknown only between two different wedges.
        """
        closed = ring.copy()
        known = numpy.flatnonzero(ring >= 0)
        for before, after in zip(known, numpy.roll(known, -1), strict=True):
            if ring[before] == ring[after] and (after - before) % len(ring) > 1:
                gap = numpy.arange(before + 1, before + (after - before) % len(ring)) % len(ring)
                closed[gap] = ring[before]
        return closed

    def _pie(self, pixels: Pixels, spec: ChartSpec) -> Readings:
        """Read a wedge per player: its share of a circle.

        Args:
            pixels (Pixels): The image.
            spec (ChartSpec): The chart.

        Returns:
            Readings: The share of each player whose wedge shows.
        """
        if spec.center is None or spec.radius is None:
            self.logger.warning("The pie %s has no center or radius.", spec.image)
            return {}
        players = list(spec.series)
        labels = self._labels(pixels, spec, players)
        angles = numpy.linspace(0.0, 2 * numpy.pi, self.PIE_SAMPLES, endpoint=False)
        xs = numpy.round(spec.center[0] + spec.radius * numpy.cos(angles)).astype(int)
        ys = numpy.round(spec.center[1] + spec.radius * numpy.sin(angles)).astype(int)
        ring = self._closed(labels[ys, xs])
        found: Readings = {}
        for position, player in enumerate(players):
            count = int((ring == position).sum())
            if count:
                found[(str(spec.period), player)] = 100.0 * count / self.PIE_SAMPLES
        self.logger.debug("Pie chart %s: %d wedges.", spec.image, len(found))
        return found

    ############################
    # Publicly Exposed Methods #
    ############################

    def read(self, data: bytes, spec: ChartSpec) -> Readings:
        """Measure the shares of a chart.

        Args:
            data (bytes): The image file.
            spec (ChartSpec): The chart and its calibration.

        Returns:
            Readings: The plausible shares, by quarter and player, none when the image no longer fits its calibration.
        """
        pixels = self._pixels(data)
        if pixels is None:
            return {}
        size = (pixels.shape[1], pixels.shape[0])
        if size != tuple(spec.size):
            self.logger.warning("The chart %s is now %s, not %s: not read.", spec.image, size, spec.size)
            return {}
        match spec.kind:
            case ChartKind.TREND:
                self.logger.info("Reading the trend chart %s.", spec.image)
                found = self._trend(pixels, spec)
            case ChartKind.BARS:
                self.logger.info("Reading the bar chart %s.", spec.image)
                found = self._bars(pixels, spec)
            case ChartKind.BUBBLES:
                self.logger.info("Reading the bubble chart %s.", spec.image)
                found = self._bubbles(pixels, spec)
            case ChartKind.PIE:
                self.logger.info("Reading the pie chart %s.", spec.image)
                found = self._pie(pixels, spec)
            case _:
                self.logger.info("The %s chart %s gives no share.", spec.kind.value, spec.image)
                found = {}
        kept = {key: value for key, value in found.items() if 0 < value <= self.MAX_SHARE}
        if len(kept) < len(found):
            self.logger.warning("%d readings of %s left out as implausible.", len(found) - len(kept), spec.image)
        return kept

    def market(self, data: bytes, spec: ChartSpec) -> Dict[str, float]:
        """Measure the market size a chart draws per quarter.

        Args:
            data (bytes): The image file.
            spec (ChartSpec): The chart and its calibration.

        Returns:
            Dict[str, float]: The size by quarter, in billions, none when the image no longer fits its calibration.
        """
        pixels = self._pixels(data)
        if pixels is None or spec.market_color is None:
            self.logger.warning("The market line of %s cannot be read.", spec.image)
            return {}
        if (pixels.shape[1], pixels.shape[0]) != tuple(spec.size):
            self.logger.warning("The chart %s changed size: its market line is not read.", spec.image)
            return {}
        mask = numpy.abs(pixels - self._rgb(spec.market_color)).sum(axis=2) <= spec.tolerance
        quarters = spec.quarters()
        left, right = spec.x_axis[0][1], spec.x_axis[1][1]
        rows = sorted(int(point[1]) for point in spec.y_axis)
        found: Dict[str, float] = {}
        for index, quarter in enumerate(quarters):
            x = left + (right - left) * index / max(len(quarters) - 1, 1)
            row = self._line(mask, x, rows[0] - 12, rows[1] + 4, pixels.shape[0])
            if row is not None:
                found[quarter] = self._at(spec.y_axis, row)
        self.logger.info("Market line of %s: %d quarters.", spec.image, len(found))
        return found
