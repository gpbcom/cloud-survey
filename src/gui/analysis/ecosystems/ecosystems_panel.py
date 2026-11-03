from __future__ import annotations

# Standard Library Imports.
import asyncio
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

# First Party Imports.
from analytics.ecosystems.config_loader import EcosystemConfigLoader
from analytics.ecosystems.data.ecosystem_loader import EcosystemLoader
from analytics.ecosystems.ecosystem_analysis import EcosystemAnalysis
from analytics.ecosystems.exception import EcosystemError
from analytics.ecosystems.help_loader import EcosystemHelpLoader
from gui.analysis.cards.chart_table_view import ChartTableView
from gui.analysis.cards.matrix_chart import MatrixChart
from gui.analysis.cards.overview_board import OverviewBoard
from gui.analysis.cards.results_card import ResultsView
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.drivers.charts.driver_bar_chart import DriverBarChart
from gui.analysis.ecosystems.ecosystems_charts import EcosystemsCharts
from gui.analysis.ecosystems.ecosystems_overview import EcosystemsOverview
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.enums import EcosystemCard, EcosystemColumn, EcosystemControl, Precedence
from models.ecosystems.help.ecosystem_help import EcosystemHelp
from storage.exception import StorageError
from storage.storage import Storage


class EcosystemsPanel(QWidget):
    """The "Ecosystem cooperation" analysis: the partners rival marketplaces share, and the platforms' encroachment.

    Attributes:
        MISSING (ClassVar[str]): The cell of a value not computed.
        COMPARED (ClassVar[List[Precedence]]): The precedences where both entries are dated and comparable.
        OVERVIEW (ClassVar[str]): The key of the overview view.
        EMPTY (ClassVar[str]): What the charts say before a run.
        theme (Theme): The application theme.
        loop (StorageLoop): Runs the database reads off the GUI thread.
        help (EcosystemHelp): The explanations shown in the tooltips.
        config (Optional[EcosystemConfig]): The scope of the analysis, `None` when it cannot be read.
        format (CardFormat): The writer of the provider names.
        run_button (QPushButton): Runs the analysis.
        summary (QLabel): What the last run did.
        marketplaces_table (ReportTable): Each marketplace's publishers and how many list elsewhere.
        shared_table (ReportTable): The shared-publisher matrix of the focus marketplaces, today.
        degree_table (ReportTable): The publishers by number of marketplaces.
        series_table (ReportTable): The configured pairs, by year of dated listing.
        precedence_table (ReportTable): Per platform, who entered its categories first.
        encroachment_table (ReportTable): Per platform and year, its launches into its partners' categories.
        charts (EcosystemsCharts): The builder of the data of the charts.
        overview_writer (EcosystemsOverview): The writer of the overview.
        overview (OverviewBoard): The headline figures and the findings of the latest run.
        reach_chart (DriverBarChart): The multihomed share of each marketplace.
        shared_chart (MatrixChart): The shared-publisher matrix of the focus marketplaces.
        degree_chart (DriverBarChart): The publishers by number of marketplaces.
        series_chart (TimeSeriesChart): The shared share of the configured pairs over the years.
        precedence_chart (MatrixChart): Who entered each platform's categories first.
        encroachment_chart (TimeSeriesChart): Each platform's launches into its partners' categories over the years.
        views (Dict[EcosystemCard, ChartTableView]): The chart over the table of each card.
        generation (int): The number of the latest run (a late answer of an earlier run is dropped).
        report (Optional[EcosystemReport]): The latest analysis shown.
        logger (Logger): The panel logger.

    Notes:
        - The measures are described in `docs/analysis/market-models/10-niche-dynamics-cooperation.md` (§10.7), whose
          tables `render-ecosystems-doc` writes from the same analysis.
        - The panel is the controls of the "Ecosystem cooperation" card (run, what the last run did), its results are
          views of the card (`result_views`): the overview, then a chart over its full table per card.
    """

    MISSING: ClassVar[str] = "-"
    OVERVIEW: ClassVar[str] = "overview"
    EMPTY: ClassVar[str] = "Run the analysis to see the results."
    COMPARED: ClassVar[List[Precedence]] = [Precedence.PARTNERS_FIRST, Precedence.SAME_YEAR, Precedence.PLATFORM_FIRST]

    def __init__(self, theme: Theme, loop: StorageLoop, logger: Optional[Logger] = None) -> None:
        """Build the panel.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): Runs the database reads off the GUI thread.
            logger (Optional[Logger]): The panel logger.
        """
        super().__init__()
        self.theme = theme
        self.loop = loop
        self.logger = logger if logger else getLogger(__name__)
        self.format = CardFormat(theme)
        problems: List[str] = []
        try:
            self.help = EcosystemHelpLoader().load()
        except EcosystemError as e:
            self.logger.warning("The ecosystem help cannot be read: %s", e)
            self.help, problems = EcosystemHelp(), [*problems, str(e)]
        try:
            self.config: Optional[EcosystemConfig] = EcosystemConfigLoader().load()
        except EcosystemError as e:
            self.logger.warning("The ecosystem configuration cannot be read: %s", e)
            self.config, problems = None, [*problems, str(e)]
        self.run_button = QPushButton(self.help.title("controls", EcosystemControl.RUN.value))
        self.run_button.setToolTip(self.help.text("controls", EcosystemControl.RUN.value))
        self.summary = QLabel(" ".join(problems) or "Run the analysis to measure the shared partners.")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        self.marketplaces_table = ReportTable(fitted=False)
        self.shared_table = ReportTable(fitted=False)
        self.degree_table = ReportTable(fitted=False)
        self.series_table = ReportTable(fitted=False)
        self.precedence_table = ReportTable(fitted=False)
        self.encroachment_table = ReportTable(fitted=False)
        self.charts = EcosystemsCharts(theme, self.format, self.help)
        self.overview_writer = EcosystemsOverview(self.help, self.format, self.COMPARED)
        self.overview = OverviewBoard(theme)
        self.reach_chart = DriverBarChart(theme, False)
        self.shared_chart = MatrixChart(theme)
        self.degree_chart = DriverBarChart(theme, False)
        self.series_chart = TimeSeriesChart(theme)
        self.precedence_chart = MatrixChart(theme)
        self.encroachment_chart = TimeSeriesChart(theme)
        self.views: Dict[EcosystemCard, ChartTableView] = {
            EcosystemCard.CONTROLS: ChartTableView(self.reach_chart, self.marketplaces_table),
            EcosystemCard.SHARED: ChartTableView(self.shared_chart, self.shared_table),
            EcosystemCard.DEGREE: ChartTableView(self.degree_chart, self.degree_table),
            EcosystemCard.SERIES: ChartTableView(self.series_chart, self.series_table),
            EcosystemCard.PRECEDENCE: ChartTableView(self.precedence_chart, self.precedence_table),
            EcosystemCard.ENCROACHMENT: ChartTableView(self.encroachment_chart, self.encroachment_table),
        }
        self._clear_charts()
        self.generation = 0
        self.report: Optional[EcosystemReport] = None
        self.run_button.clicked.connect(self.run)
        controls = QHBoxLayout()
        controls.addWidget(self.run_button)
        controls.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self.summary)
        self.logger.debug("Ecosystems panel built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _clear_charts(self) -> None:
        """Say in every chart that the analysis has not run yet."""
        for bars in (self.reach_chart, self.degree_chart):
            bars.set_bars([], message=self.EMPTY)
        for matrix in (self.shared_chart, self.precedence_chart):
            matrix.set_message(self.EMPTY)
        for lines in (self.series_chart, self.encroachment_chart):
            lines.set_message(self.EMPTY)

    def _draw(self, report: EcosystemReport, config: EcosystemConfig) -> None:
        """Draw the charts and the overview of a run.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis.
        """
        none = "Nothing measured for this view."
        self.reach_chart.set_bars(self.charts.reach_bars(report), message=none)
        self.degree_chart.set_bars(self.charts.degree_bars(report), message=none)
        rows, columns, values, texts = self.charts.shared_matrix(report, config)
        share = self.help.title("columns", EcosystemColumn.SHARE.value)
        self.shared_chart.set_matrix(
            rows, columns, values, texts, scale_title=f"{share}: the row's publishers on the column", message=none
        )
        rows, columns, values, texts = self.charts.precedence_matrix(report, config, self.COMPARED)
        compared = self.help.title("columns", EcosystemColumn.COMPARED.value)
        self.precedence_chart.set_matrix(
            rows, columns, values, texts, scale_title=f"share of the compared categories ({compared})", message=none
        )
        for chart, lines, key in (
            (self.series_chart, self.charts.series_lines(report, config), "ecosystems-series"),
            (self.encroachment_chart, self.charts.encroachment_lines(report, config), "ecosystems-encroachment"),
        ):
            if lines:
                chart.set_data(lines, [], "%", False, True, key)
            else:
                chart.set_message(none)
        self.overview.set_content(self.overview_writer.content(report, config))
        self.logger.debug("Ecosystem charts and overview drawn.")

    async def _compute(self, config: EcosystemConfig, storage: Storage) -> EcosystemReport:
        """Read the marketplaces and catalogues, then measure (on the storage thread, the measures in a worker thread).

        Args:
            config (EcosystemConfig): The scope of the analysis.
            storage (Storage): The open storage.

        Returns:
            EcosystemReport: The analysis.

        Raises:
            StorageError: If the database cannot be read.
        """
        self.logger.debug("Reading the ecosystem data, then measuring it in a worker thread.")
        data = await EcosystemLoader(config).load(storage)
        return await asyncio.to_thread(EcosystemAnalysis(config).run, EcosystemQuery(), data)

    def _headers(self, columns: List[EcosystemColumn]) -> Tuple[List[str], List[str]]:
        """Get the titles and explanations of columns.

        Args:
            columns (List[EcosystemColumn]): The columns.

        Returns:
            Tuple[List[str], List[str]]: The titles and the tooltips.
        """
        return (
            [self.help.title("columns", column.value) for column in columns],
            [self.help.text("columns", column.value) for column in columns],
        )

    def _percent(self, part: int, whole: int) -> str:
        """Print a share in percent.

        Args:
            part (int): The part.
            whole (int): The whole.

        Returns:
            str: The share, or the missing mark when the whole is zero.
        """
        return f"{100 * part / whole:.0f} %" if whole else self.MISSING

    def _show_marketplaces(self, report: EcosystemReport) -> None:
        """Write each marketplace's publishers and how many list elsewhere.

        Args:
            report (EcosystemReport): The analysis.
        """
        headers, tooltips = self._headers(
            [
                EcosystemColumn.MARKETPLACE,
                EcosystemColumn.LISTINGS,
                EcosystemColumn.PUBLISHERS,
                EcosystemColumn.DATED,
                EcosystemColumn.FIRST_YEAR,
                EcosystemColumn.MULTIHOMED,
                EcosystemColumn.ON_LEADERS,
            ]
        )
        rows = [
            [
                self.format.provider(row.provider),
                str(row.listings),
                str(row.publishers),
                self._percent(row.dated, row.listings),
                str(row.first_year) if row.first_year is not None else self.MISSING,
                self._percent(row.multihomed, row.publishers),
                self._percent(row.on_leaders, row.publishers),
            ]
            for row in sorted(report.reach, key=lambda row: -row.publishers)
        ]
        self.logger.debug("Marketplaces table shown: %d marketplaces.", len(rows))
        self.marketplaces_table.fill(headers, tooltips, rows)

    def _show_shared(self, report: EcosystemReport, config: EcosystemConfig) -> None:
        """Write the shared-publisher matrix of the focus marketplaces.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis.
        """
        names = [provider for provider in config.focus if any(row.provider is provider for row in report.reach)]
        rows: List[List[str]] = []
        for provider in names:
            cells = []
            for rival in names:
                found = report.share(provider, rival)
                cells.append(
                    self.MISSING
                    if provider is rival or found is None
                    else self._percent(found.shared, found.publishers)
                )
            rows.append([self.format.provider(provider), *cells])
        share = self.help.text("columns", EcosystemColumn.SHARE.value)
        headers = [self.help.title("columns", EcosystemColumn.SHARE.value)]
        headers.extend(self.format.provider(name) for name in names)
        if not names:
            self.logger.warning("No focus marketplace has a listing: the shared-publishers matrix is empty.")
        self.logger.debug("Shared-publishers matrix shown: %d focus marketplaces.", len(names))
        self.shared_table.fill(headers, [share for _ in headers], rows)

    def _show_degree(self, report: EcosystemReport) -> None:
        """Write the publishers by number of marketplaces.

        Args:
            report (EcosystemReport): The analysis.
        """
        headers, tooltips = self._headers([EcosystemColumn.MARKETPLACES, EcosystemColumn.PUBLISHERS])
        rows = [
            [
                str(row.marketplaces),
                str(row.publishers),
                f"{100 * row.publishers / report.publishers:.1f} %" if report.publishers else self.MISSING,
            ]
            for row in report.degrees
        ]
        self.logger.debug("Multihoming-degree table shown: %d degrees.", len(rows))
        self.degree_table.fill([*headers, "Share"], [*tooltips, ""], rows)

    def _show_series(self, report: EcosystemReport, config: EcosystemConfig) -> None:
        """Write the share of the configured pairs, by year of dated listing.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis.
        """
        years = sorted({row.year for row in report.shares if row.year is not None})
        rows: List[List[str]] = []
        for pair in config.pairs:
            cells = []
            for year in years:
                found = report.share(pair.provider, pair.rival, year)
                cells.append(
                    f"{self._percent(found.shared, found.publishers)} ({found.shared})" if found else self.MISSING
                )
            rows.append([f"{self.format.provider(pair.provider)} → {self.format.provider(pair.rival)}", *cells])
        share = self.help.text("columns", EcosystemColumn.SHARE.value)
        if not years:
            self.logger.warning("No pair has enough dated publishers in any year: the yearly table is empty.")
        self.logger.debug("Yearly shared-publishers table shown: %d pairs, %d years.", len(rows), len(years))
        self.series_table.fill(["i → j", *(str(year) for year in years)], [share for _ in range(len(years) + 1)], rows)

    def _show_precedence(self, report: EcosystemReport, config: EcosystemConfig) -> None:
        """Write, per platform, who entered its categories first.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis.
        """
        rows: List[List[str]] = []
        for provider in config.platforms:
            counts = report.precedence_counts(provider)
            if not any(counts.values()):
                continue
            compared = sum(counts[kind] for kind in self.COMPARED)
            rows.append(
                [
                    self.format.provider(provider),
                    *(str(counts[kind]) for kind in Precedence),
                    self._percent(counts[Precedence.PARTNERS_FIRST], compared),
                ]
            )
        platform, platform_tip = self._headers([EcosystemColumn.PLATFORM])
        compared_title, compared_tip = self._headers([EcosystemColumn.COMPARED])
        self.logger.debug("Precedence table shown: %d platforms.", len(rows))
        self.precedence_table.fill(
            [*platform, *(self.help.title("precedence", kind.value) for kind in Precedence), *compared_title],
            [*platform_tip, *(self.help.text("precedence", kind.value) for kind in Precedence), *compared_tip],
            rows,
        )

    def _show_encroachment(self, report: EcosystemReport, config: EcosystemConfig) -> None:
        """Write, per platform and year, its launches into its partners' categories.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis.
        """
        headers, tooltips = self._headers(
            [
                EcosystemColumn.PLATFORM,
                EcosystemColumn.YEAR,
                EcosystemColumn.LAUNCHES,
                EcosystemColumn.INTO_PARTNERS,
                EcosystemColumn.INTO_SHARE,
                EcosystemColumn.HELD,
            ]
        )
        rows = [
            [
                self.format.provider(row.provider),
                str(row.year),
                str(row.launches),
                str(row.into_partners),
                f"{100 * row.share:.0f} %",
                f"{100 * row.held:.0f} %",
            ]
            for provider in config.platforms
            for row in report.encroachment
            if row.provider is provider
        ]
        self.logger.debug("Encroachment table shown: %d platform years.", len(rows))
        self.encroachment_table.fill(headers, tooltips, rows)

    def _on_outcome(self, generation: int, report: EcosystemReport) -> None:
        """Show an analysis, unless a later run was started.

        Args:
            generation (int): The number of the run.
            report (EcosystemReport): The analysis.
        """
        if sip.isdeleted(self) or generation != self.generation or self.config is None:
            self.logger.debug("Ecosystem run %d dropped (last run %d).", generation, self.generation)
            return
        self.report = report
        self.run_button.setEnabled(True)
        self._show_marketplaces(report)
        self._show_shared(report, self.config)
        self._show_degree(report)
        self._show_series(report, self.config)
        self._show_precedence(report, self.config)
        self._show_encroachment(report, self.config)
        self._draw(report, self.config)
        multihomed = sum(row.publishers for row in report.degrees if row.marketplaces > 1)
        self.summary.setText(
            f"{len(report.reach)} marketplaces, {report.publishers} publishers ({multihomed} on two or more), "
            f"{len(report.precedences)} platform categories compared."
        )
        self.logger.info("Ecosystem analysis shown: %d marketplaces.", len(report.reach))

    def _on_error(self, error: StorageError) -> None:
        """Report a storage error.

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Ecosystems panel closed before its error was shown: %s", error)
            return
        self.logger.error("The ecosystem analysis failed: %s", error)
        self.run_button.setEnabled(True)
        self.summary.setText(f"The analysis failed: {error}")
        self.overview.set_message(f"The analysis failed: {error}")

    ############################
    # Publicly Exposed Methods #
    ############################

    def result_views(self) -> List[ResultsView]:
        """Get the views of the results, in display order: the overview, then a chart over its table per card.

        Returns:
            List[ResultsView]: The key, tab title, body, header tools and subtitle of each view.
        """
        overview: ResultsView = (
            self.OVERVIEW,
            self.help.title("cards", self.OVERVIEW),
            self.overview,
            None,
            self.help.text("cards", self.OVERVIEW),
        )
        cards: List[ResultsView] = [
            (
                card.value,
                self.help.title("cards", card.value),
                self.views[card],
                None,
                self.help.text("cards", card.value),
            )
            for card in EcosystemCard
        ]
        return [overview, *cards]

    def run(self) -> None:
        """Run the analysis."""
        if self.config is None:
            self.logger.warning("No ecosystem analysis without its configuration.")
            self.summary.setText("The ecosystem configuration cannot be read: fix conf/analysis/ecosystems.yaml.")
            return
        self.generation += 1
        self.run_button.setEnabled(False)
        self.summary.setText("Reading the marketplaces and catalogues, then measuring the shared partners...")
        self.logger.debug("Running the ecosystem analysis (generation %d).", self.generation)
        self.loop.submit(
            partial(self._compute, self.config), partial(self._on_outcome, self.generation), self._on_error
        )

    def refresh(self) -> None:
        """Mark the analysis stale (a dataset was written): the next run reads the marketplaces again."""
        if self.report is not None:
            self.summary.setText("New data was crawled: run the analysis again to include it.")
        self.logger.debug("Ecosystem analysis marked stale.")
