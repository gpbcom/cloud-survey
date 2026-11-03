from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import Dict, List, Optional, Tuple

# First Party Imports.
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.compounding.charts.coefficient_chart import CoefficientRow
from gui.analysis.drivers.charts.driver_bar_chart import DriverBar
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.markets.charts.chart_line import ChartLine
from models.pricing.pricing_report import PricingReport


class PricingCharts:
    """Turn a price-history report into the data of its charts (bars, lines and coefficient rows).

    Attributes:
        theme (Theme): The application theme.
        format (CardFormat): The writer of the provider names and colours.
        logger (Logger): The builder logger.

    Notes:
        Every chart is drawn from the same report as its table, which keeps every number: a value not computed is left
        out of the chart only.
    """

    def __init__(self, theme: Theme, card_format: CardFormat, logger: Optional[Logger] = None) -> None:
        """Initialize the builder.

        Args:
            theme (Theme): The application theme.
            card_format (CardFormat): The writer of the provider names and colours.
            logger (Optional[Logger]): The builder logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.format = card_format

    ############################
    # Internal Helpers Methods #
    ############################

    def _lines(self, points: Dict[CloudProvider, List[Tuple[date, float]]], note: str) -> List[ChartLine]:
        """Build one line per provider.

        Args:
            points (Dict[CloudProvider, List[Tuple[date, float]]]): The month and value of each point, by provider.
            note (str): What the values are, for the tooltips.

        Returns:
            List[ChartLine]: The lines, by provider name.
        """
        return [
            ChartLine(
                key=provider.value,
                label=self.format.provider(provider),
                color=self.format.color(provider),
                points=sorted(values),
                note=note,
            )
            for provider, values in sorted(points.items(), key=lambda item: self.format.provider(item[0]))
        ]

    ############################
    # Publicly Exposed Methods #
    ############################

    def coverage_bars(self, report: PricingReport) -> List[DriverBar]:
        """Build the bars of the price coverage of each provider.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[DriverBar]: The share of the catalogue with a public price, in percent, the highest first, every
                indicator of the provider in its tooltip.
        """
        bars: List[DriverBar] = []
        for row in sorted(report.providers, key=lambda item: -(item.priced or 0.0)):
            if row.priced is None:
                continue
            name = self.format.provider(row.provider)
            quote = self.format.number(None if row.quote is None else 100 * row.quote, "{:.0f} %")
            tooltip = (
                f"{name}: {row.products} products, {100 * row.priced:.0f} % priced, {quote} on quote, compute "
                f"{self.format.number(row.compute, '{:.4f}')}, egress {self.format.number(row.egress, '{:.4f}')}, "
                f"{row.free_tiers} free tiers"
            )
            bars.append((name, 100 * row.priced, None, None, self.format.color(row.provider), tooltip, None))
        self.logger.debug("%d coverage bars.", len(bars))
        return bars

    def bloc_bars(self, report: PricingReport) -> List[DriverBar]:
        """Build the bars of the price coverage of each bloc.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[DriverBar]: The share of the catalogues with a public price, in percent, every indicator in the
                tooltip.
        """
        bars: List[DriverBar] = []
        for row in report.blocs:
            if row.priced is None:
                continue
            label = self.theme.bloc_label(row.bloc)
            tooltip = (
                f"{label}: {row.products} products, {100 * row.priced:.0f} % priced, compute "
                f"{self.format.number(row.compute, '{:.4f}')}, egress {self.format.number(row.egress, '{:.4f}')}"
            )
            bars.append((label, 100 * row.priced, None, None, self.theme.bloc_color(row.bloc).name(), tooltip, None))
        self.logger.debug("%d bloc bars.", len(bars))
        return bars

    def index_lines(self, report: PricingReport) -> List[ChartLine]:
        """Build the lines of the compute index of each provider.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[ChartLine]: One line per provider, its index month by month.
        """
        points: Dict[CloudProvider, List[Tuple[date, float]]] = {}
        for row in report.index:
            points.setdefault(row.provider, []).append((row.month, row.value))
        lines = self._lines(points, "compute index (first month = 100)")
        self.logger.debug("%d index lines.", len(lines))
        return lines

    def change_lines(self, report: PricingReport) -> List[ChartLine]:
        """Build the lines of the median monthly price change of each provider.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[ChartLine]: One line per provider, its median change in percent, month by month (the months
                without a change left out).
        """
        points: Dict[CloudProvider, List[Tuple[date, float]]] = {}
        for row in report.changes:
            if row.median is not None:
                points.setdefault(row.provider, []).append((row.month, 100 * row.median))
        lines = self._lines(points, "median price change, %")
        self.logger.debug("%d change lines.", len(lines))
        return lines

    def reaction_rows(self, report: PricingReport) -> List[CoefficientRow]:
        """Build the rows of the lead-lag correlation of each pair.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[CoefficientRow]: The correlation of each pair, the strongest first (its lag and lead p-values in
                the tooltip).
        """
        rows: List[CoefficientRow] = []
        for row in sorted(report.reactions, key=lambda item: -abs(item.rho or 0.0)):
            if row.rho is None:
                continue
            pair = f"{self.format.provider(row.first)} / {self.format.provider(row.second)}"
            tooltip = (
                f"{pair}: rho {row.rho:+.2f} over {row.months} months, lag {self.format.number(row.lag, '{:.0f}')}, "
                f"first leads p {self.format.number(row.first_leads, '{:.3f}')}, second leads p "
                f"{self.format.number(row.second_leads, '{:.3f}')}"
            )
            rows.append((pair, row.rho, None, None, self.format.color(row.first), tooltip))
        self.logger.debug("%d reaction rows.", len(rows))
        return rows

    def event_rows(self, report: PricingReport) -> List[CoefficientRow]:
        """Build the rows of the egress effect of each rule and provider.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[CoefficientRow]: The difference-in-differences effect of each event and provider.
        """
        rows: List[CoefficientRow] = []
        for row in report.events:
            if row.effect is None:
                continue
            name = f"{self.format.provider(row.provider)} · {row.event}"
            tooltip = (
                f"{name}: EU change {self.format.number(row.eu_change, '{:+.3f}')}, other regions "
                f"{self.format.number(row.other_change, '{:+.3f}')}, effect {row.effect:+.3f}"
            )
            rows.append((name, row.effect, None, None, self.format.color(row.provider), tooltip))
        self.logger.debug("%d event rows.", len(rows))
        return rows

    def backtest_bars(self, report: PricingReport) -> List[DriverBar]:
        """Build the bars of the forecast back-test of each provider.

        Args:
            report (PricingReport): The analysis.

        Returns:
            List[DriverBar]: The drift error over the naive error, the best first (below 1 the drift wins, in green).
        """
        bars: List[DriverBar] = []
        for row in sorted(report.backtests, key=lambda item: item.ratio if item.ratio is not None else float("inf")):
            if row.ratio is None:
                continue
            wins = row.ratio < 1
            tooltip = (
                f"{self.format.provider(row.provider)}: {row.forecasts} forecasts, naive error "
                f"{self.format.number(row.naive, '{:.4f}')}, drift error {self.format.number(row.drift, '{:.4f}')}, "
                f"ratio {row.ratio:.2f} ({'the drift wins' if wins else 'the naive benchmark wins'})"
            )
            color = self.theme.DRIVER_POSITIVE if wins else self.theme.WARNING
            bars.append((self.format.provider(row.provider), row.ratio, None, None, color, tooltip, None))
        self.logger.debug("%d back-test bars.", len(bars))
        return bars
