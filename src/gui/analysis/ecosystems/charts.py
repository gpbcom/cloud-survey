from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import List, Optional, Sequence, Tuple

# First Party Imports.
from gui.analysis.cards.matrix_chart import MatrixTexts, MatrixValues
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.drivers.charts.driver_bar_chart import DriverBar
from gui.theme import Theme
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.enums import Precedence
from models.ecosystems.help.ecosystem_help import EcosystemHelp
from models.markets.charts.chart_line import ChartLine

type LabelledMatrix = Tuple[List[str], List[str], MatrixValues, MatrixTexts]


class EcosystemsCharts:
    """Turn an ecosystem-cooperation report into the data of its charts (bars, lines and matrices).

    Attributes:
        theme (Theme): The application theme.
        format (CardFormat): The writer of the provider names, colours and years.
        help (EcosystemHelp): The names of the precedence classes.
        logger (Logger): The builder logger.

    Notes:
        Every chart is drawn from the same report as its table,
        which keeps every number: a value not measured is left
        out of the chart only.
    """

    def __init__(
        self, theme: Theme, card_format: CardFormat, ecosystem_help: EcosystemHelp, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the builder.

        Args:
            theme (Theme): The application theme.
            card_format (CardFormat): The writer of the provider names, colours and years.
            ecosystem_help (EcosystemHelp): The names of the precedence classes.
            logger (Optional[Logger]): The builder logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.format = card_format
        self.help = ecosystem_help

    ############################
    # Publicly Exposed Methods #
    ############################

    def reach_bars(self, report: EcosystemReport) -> List[DriverBar]:
        """Build the bars of the multihomed share of each marketplace.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            List[DriverBar]: The share of its publishers also listed elsewhere, in percent, the marketplace with the
                most publishers first, every column of the table in the tooltip.
        """
        bars: List[DriverBar] = []
        for row in sorted(report.reach, key=lambda item: -item.publishers):
            if not row.publishers:
                continue
            name = self.format.provider(row.provider)
            tooltip = (
                f"{name}: {row.listings} listings, {row.publishers} publishers, {row.multihomed} multihomed, "
                f"{row.on_leaders} on a leader's marketplace, {row.dated} dated listings since "
                f"{self.format.number(row.first_year, '{:.0f}')}"
            )
            share = 100 * row.multihomed / row.publishers
            bars.append((name, share, None, None, self.format.color(row.provider), tooltip, None))
        self.logger.debug("%d reach bars.", len(bars))
        return bars

    def shared_matrix(self, report: EcosystemReport, config: EcosystemConfig) -> LabelledMatrix:
        """Build the shared-publisher matrix of the focus marketplaces.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its focus marketplaces).

        Returns:
            LabelledMatrix: The row and column names, the shared share of each pair in percent (empty on the
                diagonal) and the text of each cell.
        """
        names = [provider for provider in config.focus if any(row.provider is provider for row in report.reach)]
        values: MatrixValues = []
        texts: MatrixTexts = []
        for provider in names:
            row_values: List[Optional[float]] = []
            row_texts: List[str] = []
            for rival in names:
                found = None if provider is rival else report.share(provider, rival)
                share = 100 * found.shared / found.publishers if found and found.publishers else None
                row_values.append(share)
                row_texts.append("-" if share is None else f"{share:.0f} %")
            values.append(row_values)
            texts.append(row_texts)
        labels = [self.format.provider(name) for name in names]
        self.logger.debug("Shared-publisher matrix: %d marketplaces.", len(names))
        return labels, labels, values, texts

    def degree_bars(self, report: EcosystemReport) -> List[DriverBar]:
        """Build the bars of the publishers by number of marketplaces.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            List[DriverBar]: The share of the publishers listed on exactly that many marketplaces, in percent.
        """
        bars: List[DriverBar] = []
        for row in sorted(report.degrees, key=lambda item: item.marketplaces):
            if not report.publishers:
                continue
            label = f"{row.marketplaces} marketplace{'s' if row.marketplaces > 1 else ''}"
            share = 100 * row.publishers / report.publishers
            tooltip = f"{row.publishers} publishers on exactly {label} ({share:.1f} %)"
            bars.append((label, share, None, None, self.theme.ACCENT, tooltip, None))
        self.logger.debug("%d degree bars.", len(bars))
        return bars

    def series_lines(self, report: EcosystemReport, config: EcosystemConfig) -> List[ChartLine]:
        """Build the lines of the shared share of each configured pair, by year of dated listing.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its pairs).

        Returns:
            List[ChartLine]: One line per pair measured, its shared share in percent year by year.
        """
        years = report.years()
        lines: List[ChartLine] = []
        for pair in config.pairs:
            points = [
                (self.format.day(year), 100 * found.shared / found.publishers)
                for year in years
                if (found := report.share(pair.provider, pair.rival, year)) is not None and found.publishers
            ]
            if points:
                lines.append(
                    ChartLine(
                        key=f"{pair.provider.value}:{pair.rival.value}",
                        label=f"{self.format.provider(pair.provider)} → {self.format.provider(pair.rival)}",
                        color=self.format.color(pair.provider),
                        dots=True,
                        points=points,
                        note="shared publishers, %",
                    )
                )
        self.logger.debug("%d shared-publisher lines.", len(lines))
        return lines

    def precedence_matrix(
        self, report: EcosystemReport, config: EcosystemConfig, compared: Sequence[Precedence]
    ) -> LabelledMatrix:
        """Build the matrix of who entered each platform's categories first.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its platforms).
            compared (Sequence[Precedence]): The precedences where both entries are dated (the shares are of their
                total).

        Returns:
            LabelledMatrix: The platforms and the precedence classes, the share of each class in percent (of the
                compared categories, empty for the other classes), and the count of each cell.
        """
        rows: List[str] = []
        values: MatrixValues = []
        texts: MatrixTexts = []
        for provider in config.platforms:
            counts = report.precedence_counts(provider)
            if not any(counts.values()):
                continue
            total = sum(counts[kind] for kind in compared)
            rows.append(self.format.provider(provider))
            values.append([100 * counts[kind] / total if kind in compared and total else None for kind in Precedence])
            texts.append(
                [
                    f"{counts[kind]} ({100 * counts[kind] / total:.0f} %)"
                    if kind in compared and total
                    else str(counts[kind])
                    for kind in Precedence
                ]
            )
        columns = [self.help.title("precedence", kind.value) for kind in Precedence]
        self.logger.debug("Precedence matrix: %d platforms.", len(rows))
        return rows, columns, values, texts

    def encroachment_lines(self, report: EcosystemReport, config: EcosystemConfig) -> List[ChartLine]:
        """Build the lines of each platform's launches into its partners' categories.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its platforms).

        Returns:
            List[ChartLine]: Per platform, the share of its launches into its partners' categories (solid) and the
                share of its categories they held (dashed), in percent, year by year.
        """
        lines: List[ChartLine] = []
        for provider in config.platforms:
            rows = sorted((row for row in report.encroachment if row.provider is provider), key=lambda row: row.year)
            if not rows:
                continue
            name, color = self.format.provider(provider), self.format.color(provider)
            lines.append(
                ChartLine(
                    key=f"{provider.value}:into",
                    label=f"{name}: into partners",
                    color=color,
                    dots=True,
                    points=[(self.format.day(row.year), 100 * row.share) for row in rows],
                    note="launches into partners' categories, %",
                )
            )
            lines.append(
                ChartLine(
                    key=f"{provider.value}:held",
                    label=f"{name}: held by partners",
                    color=color,
                    dashed=True,
                    points=[(self.format.day(row.year), 100 * row.held) for row in rows],
                    note="categories held by its partners, %",
                )
            )
        self.logger.debug("%d encroachment lines.", len(lines))
        return lines
