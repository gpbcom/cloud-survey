from __future__ import annotations

# Standard Library Imports.
import asyncio
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

# First Party Imports.
from analytics.niches.config_loader import NicheConfigLoader
from analytics.niches.data.niche_loader import NicheLoader
from analytics.niches.exception import NicheError
from analytics.niches.help_loader import NicheHelpLoader
from analytics.niches.niche_analysis import NicheAnalysis
from gui.analysis.cards.chart_table_view import ChartTableView
from gui.analysis.cards.matrix_chart import MatrixChart
from gui.analysis.cards.overview_board import OverviewBoard
from gui.analysis.cards.results_card import ResultsView
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.drivers.charts.driver_bar_chart import DriverBarChart
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.analysis.niches.niches_charts import NichesCharts
from gui.analysis.niches.niches_overview import NichesOverview
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.niches.config.niche_config import NicheConfig
from models.niches.enums import NicheCard, NicheColumn, NicheControl
from models.niches.help.niche_help import NicheHelp
from models.niches.niche_query import NicheQuery
from models.niches.niche_report import NicheReport
from storage.exception import StorageError
from storage.storage import Storage


class NichesPanel(QWidget):
    """The "Niche dynamics" analysis: how the providers' catalogues spread over the domains and overlap, year by year.

    Attributes:
        MISSING (ClassVar[str]): The cell of a value not computed.
        OVERVIEW (ClassVar[str]): The key of the overview view.
        EMPTY (ClassVar[str]): What the charts say before a run.
        theme (Theme): The application theme.
        loop (StorageLoop): Runs the database reads off the GUI thread.
        help (NicheHelp): The explanations shown in the tooltips.
        config (Optional[NicheConfig]): The scope of the analysis, `None` when it cannot be read.
        format (CardFormat): The writer of the provider names.
        run_button (QPushButton): Runs the analysis.
        year (QComboBox): The year of the overlap matrix (the header tool of its view).
        year_tools (QWidget): The year picker and its caption, in the header of the overlap view.
        summary (QLabel): What the last run did.
        coverage_table (ReportTable): How much of each catalogue is dated.
        breadth_table (ReportTable): The breadth of each provider, by year.
        overlap_table (ReportTable): The overlap matrix of the year picked.
        pairs_table (ReportTable): The configured pairs, by year.
        market_table (ReportTable): The summary of the overlaps, by year.
        charts (NichesCharts): The builder of the data of the charts.
        overview_writer (NichesOverview): The writer of the overview.
        overview (OverviewBoard): The headline figures and the findings of the latest run.
        coverage_chart (DriverBarChart): The dated share of each catalogue.
        breadth_chart (TimeSeriesChart): The breadth of each focus provider over the years.
        overlap_chart (MatrixChart): The overlap matrix of the year picked.
        pairs_chart (TimeSeriesChart): The overlap of each configured pair over the years.
        market_chart (TimeSeriesChart): The median overlap, its spread and the leaders' mean over the years.
        views (Dict[NicheCard, ChartTableView]): The chart over the table of each card.
        generation (int): The number of the latest run (a late answer of an earlier run is dropped).
        report (Optional[NicheReport]): The latest analysis shown.
        logger (Logger): The panel logger.

    Notes:
        - The measures are described in `docs/analysis/market-models/10-niche-dynamics-cooperation.md`, whose tables
          `render-niches-doc` writes from the same analysis.
        - The panel is the controls of the "Niche dynamics" card (run, what the last run did), its results are views
          of the card (`result_views`): the overview, then a chart over its full table per card.
    """

    MISSING: ClassVar[str] = "-"
    OVERVIEW: ClassVar[str] = "overview"
    EMPTY: ClassVar[str] = "Run the analysis to see the results."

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
            self.help = NicheHelpLoader().load()
        except NicheError as e:
            self.logger.warning("The niche help cannot be read: %s", e)
            self.help, problems = NicheHelp(), [*problems, str(e)]
        try:
            self.config: Optional[NicheConfig] = NicheConfigLoader().load()
        except NicheError as e:
            self.logger.warning("The niche configuration cannot be read: %s", e)
            self.config, problems = None, [*problems, str(e)]
        self.run_button = QPushButton(self.help.title("controls", NicheControl.RUN.value))
        self.run_button.setToolTip(self.help.text("controls", NicheControl.RUN.value))
        self.year = QComboBox()
        self.year.setToolTip(self.help.text("controls", NicheControl.YEAR.value))
        self.summary = QLabel(" ".join(problems) or "Run the analysis to measure the niches.")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        self.coverage_table = ReportTable(fitted=False)
        self.breadth_table = ReportTable(fitted=False)
        self.overlap_table = ReportTable(fitted=False)
        self.pairs_table = ReportTable(fitted=False)
        self.market_table = ReportTable(fitted=False)
        self.charts = NichesCharts(theme, self.format, self.help, self.logger)
        self.overview_writer = NichesOverview(self.help, self.format, self.logger)
        self.overview = OverviewBoard(theme, self.logger)
        self.coverage_chart = DriverBarChart(theme, False, self.logger)
        self.breadth_chart = TimeSeriesChart(theme, self.logger)
        self.overlap_chart = MatrixChart(theme, self.logger)
        self.pairs_chart = TimeSeriesChart(theme, self.logger)
        self.market_chart = TimeSeriesChart(theme, self.logger)
        self.views: Dict[NicheCard, ChartTableView] = {
            NicheCard.CONTROLS: ChartTableView(self.coverage_chart, self.coverage_table, self.logger),
            NicheCard.BREADTH: ChartTableView(self.breadth_chart, self.breadth_table, self.logger),
            NicheCard.OVERLAP: ChartTableView(self.overlap_chart, self.overlap_table, self.logger),
            NicheCard.PAIRS: ChartTableView(self.pairs_chart, self.pairs_table, self.logger),
            NicheCard.MARKET: ChartTableView(self.market_chart, self.market_table, self.logger),
        }
        self._clear_charts()
        self.generation = 0
        self.report: Optional[NicheReport] = None
        self.run_button.clicked.connect(self.run)
        self.year.currentIndexChanged.connect(self._on_year)
        self.year_tools = QWidget()
        year_row = QHBoxLayout(self.year_tools)
        year_row.setContentsMargins(0, 0, 0, 0)
        year_row.addWidget(QLabel(self.help.title("controls", NicheControl.YEAR.value)))
        year_row.addWidget(self.year)
        controls = QHBoxLayout()
        controls.addWidget(self.run_button)
        controls.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self.summary)
        self.logger.debug("Niches panel built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _clear_charts(self) -> None:
        """Say in every chart that the analysis has not run yet."""
        self.coverage_chart.set_bars([], message=self.EMPTY)
        for chart in (self.breadth_chart, self.pairs_chart, self.market_chart):
            chart.set_message(self.EMPTY)
        self.overlap_chart.set_message(self.EMPTY)

    def _draw(self, report: NicheReport, config: NicheConfig) -> None:
        """Draw the charts and the overview of a run (the overlap matrix follows the year picked).

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis.
        """
        none = "Nothing measured for this view."
        self.coverage_chart.set_bars(self.charts.coverage_bars(report), message=none)
        for chart, lines, key in (
            (self.breadth_chart, self.charts.breadth_lines(report, config), "niches-breadth"),
            (self.pairs_chart, self.charts.pair_lines(report, config), "niches-pairs"),
            (self.market_chart, self.charts.market_lines(report), "niches-market"),
        ):
            if lines:
                chart.set_data(lines, [], "", False, True, key)
            else:
                chart.set_message(none)
        self.overview.set_content(self.overview_writer.content(report, config))
        self.logger.debug("Niche charts and overview drawn.")

    async def _compute(self, config: NicheConfig, storage: Storage) -> NicheReport:
        """Read the catalogues and measure the niches (on the storage thread, the measures in a worker thread).

        Args:
            config (NicheConfig): The scope of the analysis.
            storage (Storage): The open storage.

        Returns:
            NicheReport: The analysis.

        Raises:
            StorageError: If the database cannot be read.
        """
        self.logger.debug("Reading the niche data, then measuring it in a worker thread.")
        data = await NicheLoader(config).load(storage)
        return await asyncio.to_thread(NicheAnalysis(config).run, NicheQuery(), data)

    def _headers(self, columns: List[NicheColumn]) -> Tuple[List[str], List[str]]:
        """Get the titles and explanations of columns.

        Args:
            columns (List[NicheColumn]): The columns.

        Returns:
            Tuple[List[str], List[str]]: The titles and the tooltips.
        """
        return (
            [self.help.title("columns", column.value) for column in columns],
            [self.help.text("columns", column.value) for column in columns],
        )

    def _show_coverage(self, report: NicheReport) -> None:
        """Write how much of each catalogue is dated.

        Args:
            report (NicheReport): The analysis.
        """
        headers, tooltips = self._headers(
            [NicheColumn.PROVIDER, NicheColumn.PRODUCTS, NicheColumn.DATED, NicheColumn.DATED_SHARE]
        )
        rows = [
            [
                self.format.provider(row.provider),
                str(row.products),
                str(row.dated),
                f"{100 * row.dated / row.products:.0f} %" if row.products else self.MISSING,
            ]
            for row in sorted(report.coverage, key=lambda row: -row.products)
        ]
        self.logger.debug("Coverage table shown: %d catalogues.", len(rows))
        self.coverage_table.fill(headers, tooltips, rows)

    def _show_breadth(self, report: NicheReport, config: NicheConfig) -> None:
        """Write the breadth of the focus providers, by year.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis.
        """
        years = report.years()
        rows: List[List[str]] = []
        for provider in config.focus:
            cells = []
            for year in years:
                found = report.breadth(provider, year)
                cells.append(f"{found.breadth:.1f}" if found else self.MISSING)
            rows.append([self.format.provider(provider), *cells])
        title, tooltip = self._headers([NicheColumn.PROVIDER])
        breadth = self.help.text("columns", NicheColumn.BREADTH.value)
        if not years:
            self.logger.warning("No year was measured: the breadth table is empty.")
        self.logger.debug("Breadth table shown: %d providers, %d years.", len(rows), len(years))
        self.breadth_table.fill([*title, *(str(year) for year in years)], [*tooltip, *(breadth for _ in years)], rows)

    def _show_overlap(self, year: int) -> None:
        """Write the overlap matrix of a year.

        Args:
            year (int): The year.
        """
        report = self.report
        if report is None:
            self.logger.debug("No niche analysis yet: no overlap matrix to show.")
            return
        names = [row.provider for row in report.breadths if row.year == year]
        alpha = self.help.text("columns", NicheColumn.ALPHA.value)
        rows: List[List[str]] = []
        for provider in names:
            cells = []
            for rival in names:
                found = report.overlap(provider, rival, year)
                cells.append("1.00" if provider is rival else f"{found.alpha:.2f}" if found else self.MISSING)
            rows.append([self.format.provider(provider), *cells])
        headers = [f"{self.help.title('columns', NicheColumn.ALPHA.value)} ({year})"]
        headers.extend(self.format.provider(name) for name in names)
        self.logger.debug("Overlap matrix of %d shown: %d providers.", year, len(names))
        self.overlap_table.fill(headers, [alpha for _ in headers], rows)
        labels, values, texts = self.charts.overlap_matrix(report, year)
        self.overlap_chart.set_matrix(
            labels,
            labels,
            values,
            texts,
            scale_title=f"{self.help.title('columns', NicheColumn.ALPHA.value)} {year}: the column presses on the row",
            message="Nothing measured for this year.",
        )

    def _show_pairs(self, report: NicheReport, config: NicheConfig) -> None:
        """Write the overlap of the configured pairs, by year.

        Args:
            report (NicheReport): The analysis.
            config (NicheConfig): The scope of the analysis.
        """
        years = report.years()
        rows: List[List[str]] = []
        for pair in config.pairs:
            cells = []
            for year in years:
                found = report.overlap(pair.provider, pair.rival, year)
                cells.append(f"{found.alpha:.2f}" if found else self.MISSING)
            rows.append([f"{self.format.provider(pair.provider)} ← {self.format.provider(pair.rival)}", *cells])
        alpha = self.help.text("columns", NicheColumn.ALPHA.value)
        self.logger.debug("Pairs table shown: %d pairs, %d years.", len(rows), len(years))
        self.pairs_table.fill(["i ← j", *(str(year) for year in years)], [alpha for _ in range(len(years) + 1)], rows)

    def _show_market(self, report: NicheReport) -> None:
        """Write the summary of the overlaps, by year.

        Args:
            report (NicheReport): The analysis.
        """
        headers, tooltips = self._headers(
            [
                NicheColumn.YEAR,
                NicheColumn.PROVIDERS,
                NicheColumn.MEDIAN,
                NicheColumn.P10,
                NicheColumn.P90,
                NicheColumn.LEADERS,
            ]
        )
        rows = [
            [
                str(row.year),
                str(row.providers),
                f"{row.median:.2f}",
                f"{row.p10:.2f}",
                f"{row.p90:.2f}",
                f"{row.leaders:.2f}" if row.leaders is not None else self.MISSING,
            ]
            for row in report.market
        ]
        self.logger.debug("Market table shown: %d years.", len(rows))
        self.market_table.fill(headers, tooltips, rows)

    def _on_year(self, index: int) -> None:
        """Show the overlap matrix of the year picked.

        Args:
            index (int): The index of the year in the picker.
        """
        value = self.year.itemData(index)
        if not isinstance(value, int):
            self.logger.debug("Year picker entry %d holds no year: the overlap matrix is kept.", index)
            return
        self.logger.debug("Year %d picked: showing its overlap matrix.", value)
        self._show_overlap(value)

    def _on_outcome(self, generation: int, report: NicheReport) -> None:
        """Show an analysis, unless a later run was started.

        Args:
            generation (int): The number of the run.
            report (NicheReport): The analysis.
        """
        if sip.isdeleted(self) or generation != self.generation or self.config is None:
            self.logger.debug("Niche run %d dropped (last run %d).", generation, self.generation)
            return
        self.report = report
        self.run_button.setEnabled(True)
        self._show_coverage(report)
        self._show_breadth(report, self.config)
        self._show_pairs(report, self.config)
        self._show_market(report)
        years = report.years()
        self.year.blockSignals(True)
        self.year.clear()
        for year in years:
            self.year.addItem(str(year), year)
        self.year.setCurrentIndex(len(years) - 1)
        self.year.blockSignals(False)
        if years:
            self._show_overlap(years[-1])
        self._draw(report, self.config)
        self.summary.setText(
            f"{len(report.coverage)} catalogues, {len(years)} years, {report.domains} domains, "
            f"{len(report.overlaps)} overlaps measured."
        )
        self.logger.info("Niche analysis shown: %d years.", len(years))

    def _on_error(self, error: StorageError) -> None:
        """Report a storage error.

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Niches panel closed before its error was shown: %s", error)
            return
        self.logger.error("The niche analysis failed: %s", error)
        self.run_button.setEnabled(True)
        self.summary.setText(f"The analysis failed: {error}")
        self.overview.set_message(f"The analysis failed: {error}")

    ############################
    # Publicly Exposed Methods #
    ############################

    def result_views(self) -> List[ResultsView]:
        """Get the views of the results, in display order: the overview, then a chart over its table per card.

        Returns:
            List[ResultsView]: The key, tab title, body, header tools (the year picker of the overlap matrix) and
                subtitle of each view.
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
                self.year_tools if card is NicheCard.OVERLAP else None,
                self.help.text("cards", card.value),
            )
            for card in NicheCard
        ]
        return [overview, *cards]

    def run(self) -> None:
        """Run the analysis."""
        if self.config is None:
            self.logger.warning("No niche analysis without its configuration.")
            self.summary.setText("The niche configuration cannot be read: fix conf/analysis/niches.yaml.")
            return
        self.generation += 1
        self.run_button.setEnabled(False)
        self.summary.setText("Reading the catalogues, then measuring the niches...")
        self.logger.debug("Running the niche analysis (generation %d).", self.generation)
        self.loop.submit(
            partial(self._compute, self.config), partial(self._on_outcome, self.generation), self._on_error
        )

    def refresh(self) -> None:
        """Mark the analysis stale (a dataset was written): the next run reads the catalogues again."""
        if self.report is not None:
            self.summary.setText("New data was crawled: run the analysis again to include it.")
        self.logger.debug("Niche analysis marked stale.")
