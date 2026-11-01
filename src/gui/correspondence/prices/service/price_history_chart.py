from __future__ import annotations

# Standard Library Imports.
from datetime import UTC, date, datetime
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

# First Party Imports.
from analytics.prices.insights.price_history import PriceHistory
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.cloud.prices.analysis.price_series import PriceSeries
from models.cloud.prices.stored.stored_price import StoredPrice
from models.markets.charts.chart_line import ChartLine
from storage.exception import StorageError


class PriceHistoryChart(QWidget):
    """The prices of a service over time: the selected price, or the dimensions of the service which changed most.

    Attributes:
        PALETTE (ClassVar[List[str]]): The colours of the lines of a service (Okabe-Ito, colour-blind safe).
        SERIES (ClassVar[int]): The dimensions of a service drawn at most.
        TEXT (ClassVar[int]): The characters of a line key or name at most.
        theme (Theme): The application theme.
        loop (StorageLoop): The storage thread of the GUI.
        chart (TimeSeriesChart): The chart.
        caption (QLabel): What the chart shows.
        generation (int): The number of reads asked for, so that only the latest one is drawn.
        logger (Logger): The chart logger.

    Notes:
        - Each change of a price opens a new row (its former one closed): a line is drawn as steps, flat from
          each row's start to the next one's (or to today for the current one).
        - Without a selected price, the service's dimensions are drawn (`PriceHistory`), those which changed most
          first.
    """

    PALETTE: ClassVar[List[str]] = ["#0072b2", "#e69f00", "#009e73", "#d55e00", "#cc79a7", "#56b4e9", "#999999"]
    SERIES: ClassVar[int] = 7
    TEXT: ClassVar[int] = 120

    def __init__(self, theme: Theme, loop: StorageLoop, logger: Optional[Logger] = None) -> None:
        """Build an empty chart.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            logger (Optional[Logger]): The chart logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.loop = loop
        self.generation = 0
        self.chart = TimeSeriesChart(theme, self.logger)
        self.caption = QLabel()
        self.caption.setObjectName("muted")
        self.caption.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.caption)
        layout.addWidget(self.chart, 1)
        self.clear("Select a service in the diagram to see its price history.")
        self.logger.debug("Price history chart built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _steps(
        self, points: Sequence[Tuple[datetime, Optional[Decimal]]], end: Optional[datetime]
    ) -> List[Tuple[date, float]]:
        """Draw prices as steps.

        Args:
            points (Sequence[Tuple[datetime, Optional[Decimal]]]): Each start and price, oldest first.
            end (Optional[datetime]): When the last one ended, `None` while it applies (drawn to today).

        Returns:
            List[Tuple[date, float]]: The points of the line: each price at its start and before the next one.
        """
        steps: List[Tuple[date, float]] = []
        priced = [(start, price) for start, price in points if price is not None]
        for index, (start, price) in enumerate(priced):
            stop = priced[index + 1][0] if index + 1 < len(priced) else end or datetime.now(UTC)
            steps.append((start.date(), float(price)))
            steps.append((max(stop.date(), start.date()), float(price)))
        self.logger.debug("%d of %d price points drawn as steps.", len(priced), len(points))
        return steps

    def _line(self, key: str, label: str, color: str, steps: List[Tuple[date, float]]) -> ChartLine:
        """Build a line.

        Args:
            key (str): What it is.
            label (str): Its name.
            color (str): Its colour.
            steps (List[Tuple[date, float]]): Its points.

        Returns:
            ChartLine: The line, its key and name shortened.
        """
        return ChartLine(key=key[: self.TEXT], label=label[: self.TEXT], color=color, points=steps, dots=True)

    def _on_rows(self, generation: int, label: str, rows: List[StoredPrice]) -> None:
        """Draw the history of a price (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            label (str): What the price is.
            rows (List[StoredPrice]): Its rows, oldest first.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Outdated price history of read %d dropped.", generation)
            return
        points = [(row.valid_from, row.price) for row in rows if row.valid_from is not None]
        steps = self._steps(points, rows[-1].valid_to if rows else None)
        if not steps:
            self.logger.warning("The price %s has no amount to draw.", label)
            self.chart.set_message("This price has no amount (on request, included or not public).")
            return
        first = rows[0]
        color = self.theme.PROVIDER_COLORS.get(first.provider, self.PALETTE[0])
        unit = f"{first.currency or ''}/{first.unit.value}".lstrip("/")
        self.chart.set_data([self._line(first.sku_key, label, color, steps)], [], unit, False, True, first.sku_key)
        changes = len(points) - 1
        self.caption.setText(f"{label}: {changes} change{'s' if changes != 1 else ''} since it was first read.")
        self.logger.info("Price history of %s drawn: %d rows.", first.sku_key, len(rows))

    def _on_series(self, generation: int, label: str, series: List[PriceSeries]) -> None:
        """Draw the dimensions of a service (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            label (str): What the service is.
            series (List[PriceSeries]): Its dimensions, those which changed most first.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Outdated service price history of read %d dropped.", generation)
            return
        lines: List[ChartLine] = []
        for index, line in enumerate(series[: self.SERIES]):
            steps = self._steps([(point.valid_from, point.price) for point in line.points], None)
            if steps:
                color = self.PALETTE[index % len(self.PALETTE)]
                lines.append(self._line(line.sku_key, line.label or line.sku_key, color, steps))
        if not lines:
            self.logger.warning("The service %s has no price history to draw.", label)
            self.chart.set_message("No price of this service has an amount yet.")
            self.caption.setText(f"{label}: no price history.")
            return
        unit = f"{series[0].currency or ''}/{series[0].unit.value}".lstrip("/")
        self.chart.set_data(lines, [], unit, False, True, f"service:{label}")
        self.caption.setText(
            f"{label}: {len(lines)} of its prices over time, those which changed most first. "
            "Select a price above to see it alone."
        )
        self.logger.info("Service price history of %s drawn: %d lines.", label, len(lines))

    def _on_error(self, error: StorageError) -> None:
        """Report a read which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Price history chart closed before its error was shown: %s", error)
            return
        self.logger.error("The price history cannot be read: %s", error)
        self.chart.set_message(f"The price history cannot be read: {error}")

    ############################
    # Publicly Exposed Methods #
    ############################

    def clear(self, message: str) -> None:
        """Draw nothing (a late answer of the former selection is dropped).

        Args:
            message (str): Why.
        """
        self.generation += 1
        self.chart.set_message(message)
        self.caption.setText("")
        self.logger.debug("Price history cleared: %s", message)

    def show_price(self, provider: CloudProvider, sku_key: str, label: str) -> None:
        """Draw the history of a price.

        Args:
            provider (CloudProvider): Its provider.
            sku_key (str): Its priced dimension.
            label (str): What it is, for the caption.
        """
        self.generation += 1
        generation = self.generation
        self.chart.set_message("Reading\u2026")
        self.logger.debug("Reading the price history of %s %s.", provider.value, sku_key)
        self.loop.submit(
            lambda storage: storage.prices.history(provider.value, sku_key),
            lambda rows: self._on_rows(generation, label, rows),
            self._on_error,
        )

    def show_service(self, product_id: int, label: str) -> None:
        """Draw the prices of a service over time, those which changed most.

        Args:
            product_id (int): The catalogue product of the service.
            label (str): Its name, for the caption.
        """
        self.generation += 1
        generation, limit = self.generation, self.SERIES
        self.chart.set_message("Reading\u2026")
        self.logger.debug("Reading the price history of the service %d.", product_id)
        self.loop.submit(
            lambda storage: PriceHistory(storage, self.logger).product_series(product_id, limit),
            lambda series: self._on_series(generation, label, series),
            self._on_error,
        )
