from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import List, Optional, Tuple

# First Party Imports.
from gui.analysis.cards.matrix_chart import MatrixTexts, MatrixValues
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.drivers.charts.driver_bar_chart import DriverBar
from gui.theme import Theme
from models.markets.charts.chart_line import ChartLine
from models.niches.config.niche_config import NicheConfig
from models.niches.enums import NicheColumn
from models.niches.help.niche_help import NicheHelp
from models.niches.niche_report import NicheReport

type OverlapMatrix = Tuple[List[str], MatrixValues, MatrixTexts]


class NichesCharts:
    """Turn a niche-dynamics report into the data of its charts (bars, lines and the overlap matrix).

    Attributes:
        theme (Theme): The application theme.
        format (CardFormat): The writer of the provider names, colours and years.
        help (NicheHelp): The names of the measures (the column titles of the tables).
        logger (Logger): The builder logger.

    Notes:
        Every chart is drawn from the same report as its table,
        which keeps every number: a value not measured is left
        out of the chart only.
    """

    def __init__(
        self, theme: Theme, card_format: CardFormat, niche_help: NicheHelp, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the builder.

        Args:
            theme (Theme): The application theme.
            card_format (CardFormat): The writer of the provider names, colours and years.
            niche_help (NicheHelp): The names of the measures.
            logger (Optional[Logger]): The builder logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.format = card_format
        self.help = niche_help

    ############################
    # Internal Helpers Methods #
    ############################

    def _line(self, key: str, label: str, color: str, points: List[Tuple[date, float]], note: str) -> ChartLine:
        """Build a yearly line.

        Args:
            key (str): What the line is.
            label (str): Its name.
            color (str): Its colour.
            points (List[Tuple[date, float]]): Its values, by year (placed mid-year).
            note (str): What its values are, for the tooltips.

        Returns:
            ChartLine: The line, its points as dots (yearly values).
        """
        return ChartLine(key=key, label=label, color=color, dots=True, points=sorted(points), note=note)

    ############################
    # Publicly Exposed Methods #
    ############################

    def coverage_bars(self, report: NicheReport) -> List[DriverBar]:
        """Build the bars of the dated share of each catalogue.

        Args:
            report (NicheReport): The analysis.

        Returns:
            List[DriverBar]: The share of the products with a launch date, in percent, the largest catalogue first.
        """
        bars: List[DriverBar] = [
            (
                self.format.provider(row.provider),
                100 * row.dated / row.products,
                None,
                None,
                self.format.color(row.provider),
                f"{self.format.provider(row.provider)}: {row.dated} of {row.products} products dated",
                None,
            )
            for row in sorted(report.coverage, key=lambda item: -item.products)
            if row.products
        ]
        self.logger.debug("%d coverage bars.", len(bars))
        return bars

    def breadth_lines(self, report: NicheReport, config: NicheConfig) -> List[ChartLine]:
        """Build the lines of the breadth of each focus provider.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis (its focus providers).

        Returns:
            List[ChartLine]: One line per focus provider measured, its Levins breadth year by year.
        """
        lines: List[ChartLine] = []
        for provider in config.focus:
            points = [(self.format.day(row.year), row.breadth) for row in report.breadths if row.provider is provider]
            if points:
                name = self.format.provider(provider)
                lines.append(self._line(provider.value, name, self.format.color(provider), points, "Levins breadth"))
        self.logger.debug("%d breadth lines.", len(lines))
        return lines

    def overlap_matrix(self, report: NicheReport, year: int) -> OverlapMatrix:
        """Build the overlap matrix of a year.

        Args:
            report (NicheReport): The analysis.
            year (int): The year.

        Returns:
            OverlapMatrix: The provider names (rows and columns), the overlap of each pair (1 on the diagonal) and the
                text of each cell.
        """
        names = [row.provider for row in report.breadths if row.year == year]
        values: MatrixValues = []
        texts: MatrixTexts = []
        for provider in names:
            row_values: List[Optional[float]] = []
            row_texts: List[str] = []
            for rival in names:
                found = report.overlap(provider, rival, year)
                value = 1.0 if provider is rival else found.alpha if found else None
                row_values.append(value)
                row_texts.append("-" if value is None else f"{value:.2f}")
            values.append(row_values)
            texts.append(row_texts)
        self.logger.debug("Overlap matrix of %d: %d providers.", year, len(names))
        return [self.format.provider(name) for name in names], values, texts

    def pair_lines(self, report: NicheReport, config: NicheConfig) -> List[ChartLine]:
        """Build the lines of the overlap of each configured pair.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis (its pairs).

        Returns:
            List[ChartLine]: One line per pair measured, its overlap year by year, in the colour of the provider under
                pressure.
        """
        lines: List[ChartLine] = []
        for pair in config.pairs:
            points = [
                (self.format.day(row.year), row.alpha)
                for row in report.overlaps
                if row.provider is pair.provider and row.rival is pair.rival
            ]
            if points:
                label = f"{self.format.provider(pair.provider)} ← {self.format.provider(pair.rival)}"
                key = f"{pair.provider.value}:{pair.rival.value}"
                lines.append(self._line(key, label, self.format.color(pair.provider), points, "overlap alpha"))
        self.logger.debug("%d pair lines.", len(lines))
        return lines

    def market_lines(self, report: NicheReport) -> List[ChartLine]:
        """Build the lines of the market summary.

        Args:
            report (NicheReport): The analysis.

        Returns:
            List[ChartLine]: The median overlap, its 10th and 90th percentiles (dashed) and the leaders' mean.
        """
        rows = sorted(report.market, key=lambda row: row.year)
        if not rows:
            return []
        day = self.format.day
        lines = [
            ChartLine(
                key="median",
                label=self.help.title("columns", NicheColumn.MEDIAN.value),
                color=self.theme.ACCENT,
                dots=True,
                points=[(day(row.year), row.median) for row in rows],
            ),
            ChartLine(
                key="p10",
                label=self.help.title("columns", NicheColumn.P10.value),
                color=self.theme.TEXT_MUTED,
                dashed=True,
                points=[(day(row.year), row.p10) for row in rows],
            ),
            ChartLine(
                key="p90",
                label=self.help.title("columns", NicheColumn.P90.value),
                color=self.theme.TEXT_MUTED,
                dashed=True,
                points=[(day(row.year), row.p90) for row in rows],
            ),
        ]
        leaders = [(day(row.year), row.leaders) for row in rows if row.leaders is not None]
        if leaders:
            lines.append(
                ChartLine(
                    key="leaders",
                    label=self.help.title("columns", NicheColumn.LEADERS.value),
                    color=self.theme.WARNING,
                    dots=True,
                    points=leaders,
                )
            )
        self.logger.debug("%d market lines.", len(lines))
        return lines
