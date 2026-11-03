from __future__ import annotations

# Standard Library Imports.
import asyncio
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

# First Party Imports.
from analytics.archive.archive_files import ArchiveFiles
from analytics.archive.exception import ArchiveError
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.data.pricing_loader import PricingLoader
from analytics.pricing.exception import PricingError
from analytics.pricing.help_loader import PricingHelpLoader
from analytics.pricing.pricing_analysis import PricingAnalysis
from gui.analysis.cards.chart_table_view import ChartTableView
from gui.analysis.cards.overview_board import OverviewBoard
from gui.analysis.cards.results_card import ResultsView
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.compounding.charts.coefficient_chart import CoefficientChart
from gui.analysis.drivers.charts.driver_bar_chart import DriverBarChart
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.analysis.pricing.pricing_charts import PricingCharts
from gui.analysis.pricing.pricing_overview import PricingOverview
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.archive.history.price_history import PriceHistory
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.config.pricing_config import PricingConfig
from models.pricing.enums import PricingCard, PricingColumn, PricingControl
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.pricing_report import PricingReport
from storage.exception import StorageError
from storage.storage import Storage


class PricingPanel(QWidget):
    """The "Price history" analysis: the providers' price indicators today, and their prices over the history.

    Attributes:
        MISSING (ClassVar[str]): The cell of a value not computed.
        NO_PROFILE (ClassVar[str]): The entry of the profile picker measuring the compute prices.
        OVERVIEW (ClassVar[str]): The key of the overview view.
        EMPTY (ClassVar[str]): What the charts say before a run.
        theme (Theme): The application theme.
        loop (StorageLoop): Runs the database reads off the GUI thread.
        help (PricingHelp): The explanations shown in the tooltips.
        config (Optional[PricingConfig]): The scope of the analysis, `None` when it cannot be read.
        history (PriceHistory): The key resets of the stored history.
        format (CardFormat): The writer of the provider names.
        run_button (QPushButton): Runs the analysis.
        profile_box (QComboBox): The usage profile whose monthly cost replaces the compute prices, none by default.
        profiles (Dict[str, UsageProfile]): The usage profiles offered, by name.
        summary (QLabel): What the last run did.
        tables (Dict[PricingCard, ReportTable]): The table of each view (every number of the results).
        charts (PricingCharts): The builder of the data of the charts.
        overview_writer (PricingOverview): The writer of the overview.
        overview (OverviewBoard): The headline figures and the findings of the latest run.
        coverage_chart (DriverBarChart): The price coverage of each provider.
        blocs_chart (DriverBarChart): The price coverage of each bloc.
        index_chart (TimeSeriesChart): The compute index of each provider over the history.
        changes_chart (TimeSeriesChart): The median monthly price change of each provider.
        reactions_chart (CoefficientChart): The lead-lag correlation of each pair.
        events_chart (CoefficientChart): The egress effect of each rule and provider.
        backtest_chart (DriverBarChart): The forecast error ratio of each provider.
        views (Dict[PricingCard, ChartTableView]): The chart over the table of each card.
        generation (int): The number of the latest run (a late answer of an earlier run is dropped).
        report (Optional[PricingReport]): The latest analysis shown.
        logger (Logger): The panel logger.

    Notes:
        - The measures are described in `docs/analysis/price-history.md`, whose tables `render-prices-doc` writes from
          the same analysis.
        - The panel is the controls of the "Price history" card (run, profile, what the last run did), its results
          are views of the card (`views`): the overview, then a chart over its full table per card.
    """

    MISSING: ClassVar[str] = "-"
    NO_PROFILE: ClassVar[str] = "Compute basket (no usage profile)"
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
            self.help = PricingHelpLoader().load()
        except PricingError as e:
            self.logger.warning("The price-history help cannot be read: %s", e)
            self.help, problems = PricingHelp(), [*problems, str(e)]
        try:
            self.config: Optional[PricingConfig] = PricingConfigLoader().load()
            self.history = ArchiveFiles().history()
        except (PricingError, ArchiveError) as e:
            self.logger.warning("The price-history configuration cannot be read: %s", e)
            self.config, self.history, problems = None, PriceHistory(), [*problems, str(e)]
        self.run_button = QPushButton(self.help.title("controls", PricingControl.RUN.value))
        self.run_button.setToolTip(self.help.text("controls", PricingControl.RUN.value))
        self.summary = QLabel(" ".join(problems) or "Run the analysis to measure the prices.")
        self.summary.setObjectName("muted")
        self.summary.setWordWrap(True)
        self.tables: Dict[PricingCard, ReportTable] = {card: ReportTable(fitted=False) for card in PricingCard}
        self.charts = PricingCharts(theme, self.format, self.logger)
        self.overview_writer = PricingOverview(self.help, self.format, self.logger)
        self.overview = OverviewBoard(theme, self.logger)
        self.coverage_chart = DriverBarChart(theme, False, self.logger)
        self.blocs_chart = DriverBarChart(theme, False, self.logger)
        self.index_chart = TimeSeriesChart(theme, self.logger)
        self.changes_chart = TimeSeriesChart(theme, self.logger)
        self.reactions_chart = CoefficientChart(theme, logger=self.logger)
        self.events_chart = CoefficientChart(theme, logger=self.logger)
        self.backtest_chart = DriverBarChart(theme, False, self.logger)
        chart_of: Dict[PricingCard, QWidget] = {
            PricingCard.CONTROLS: self.coverage_chart,
            PricingCard.BLOCS: self.blocs_chart,
            PricingCard.INDEX: self.index_chart,
            PricingCard.CHANGES: self.changes_chart,
            PricingCard.REACTIONS: self.reactions_chart,
            PricingCard.EVENTS: self.events_chart,
            PricingCard.BACKTEST: self.backtest_chart,
        }
        self.views: Dict[PricingCard, ChartTableView] = {
            card: ChartTableView(chart_of[card], self.tables[card], self.logger) for card in PricingCard
        }
        self._clear_charts()
        self.generation = 0
        self.report: Optional[PricingReport] = None
        self.profile_box = QComboBox()
        self.profile_box.addItem(self.NO_PROFILE, "")
        self.profile_box.setToolTip(self.help.text("controls", PricingControl.PROFILE.value))
        self.profiles: Dict[str, UsageProfile] = {}
        self.run_button.clicked.connect(self.run)
        controls = QHBoxLayout()
        controls.addWidget(self.run_button)
        controls.addWidget(self.profile_box)
        controls.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(controls)
        layout.addWidget(self.summary)
        self.logger.debug("Pricing panel built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _clear_charts(self) -> None:
        """Say in every chart that the analysis has not run yet."""
        for bars in (self.coverage_chart, self.blocs_chart, self.backtest_chart):
            bars.set_bars([], message=self.EMPTY)
        for lines in (self.index_chart, self.changes_chart):
            lines.set_message(self.EMPTY)
        for rows in (self.reactions_chart, self.events_chart):
            rows.set_rows([], message=self.EMPTY)

    def _draw(self, report: PricingReport) -> None:
        """Draw the charts and the overview of a run.

        Args:
            report (PricingReport): The analysis.
        """
        none = "Nothing measured for this view."
        self.coverage_chart.set_bars(self.charts.coverage_bars(report), message=none)
        self.blocs_chart.set_bars(self.charts.bloc_bars(report), message=none)
        self.backtest_chart.set_bars(self.charts.backtest_bars(report), message=none)
        for chart, lines, unit, key in (
            (self.index_chart, self.charts.index_lines(report), "", "pricing-index"),
            (self.changes_chart, self.charts.change_lines(report), "%", "pricing-changes"),
        ):
            if lines:
                chart.set_data(lines, [], unit, False, False, key)
            else:
                chart.set_message(none)
        self.reactions_chart.set_rows(self.charts.reaction_rows(report), message=none, key="pricing-reactions")
        self.events_chart.set_rows(self.charts.event_rows(report), message=none, key="pricing-events")
        self.overview.set_content(self.overview_writer.content(report))
        self.logger.debug("Price charts and overview drawn.")

    async def _compute(self, config: PricingConfig, profile: Optional[UsageProfile], storage: Storage) -> PricingReport:
        """Read the price history and measure it (on the storage thread, the measures in a worker thread).

        Args:
            config (PricingConfig): The scope of the analysis.
            profile (Optional[UsageProfile]): The usage profile whose monthly cost replaces the compute prices.
            storage (Storage): The open storage.

        Returns:
            PricingReport: The analysis.

        Raises:
            StorageError: If the database cannot be read.
        """
        data = await PricingLoader(config).load(storage, profile)
        return await asyncio.to_thread(PricingAnalysis(config, self.history).run, data)

    def _fill(self, card: PricingCard, columns: List[PricingColumn], rows: List[List[str]]) -> None:
        """Fill the table of a card.

        Args:
            card (PricingCard): The card.
            columns (List[PricingColumn]): Its columns.
            rows (List[List[str]]): Its cells.
        """
        self.tables[card].fill(
            [self.help.title("columns", column.value) for column in columns],
            [self.help.text("columns", column.value) for column in columns],
            rows,
        )

    def _number(self, value: Optional[float], digits: int = 4) -> str:
        """Print a figure.

        Args:
            value (Optional[float]): The figure.
            digits (int): The decimals.

        Returns:
            str: The figure, or the missing mark.
        """
        return self.MISSING if value is None else f"{value:.{digits}f}"

    def _share(self, value: Optional[float]) -> str:
        """Print a share in percent.

        Args:
            value (Optional[float]): The share.

        Returns:
            str: The percentage, or the missing mark.
        """
        return self.MISSING if value is None else f"{100 * value:.0f} %"

    def _show(self, report: PricingReport) -> None:
        """Write every card.

        Args:
            report (PricingReport): The analysis.
        """
        provider = self.format.provider
        self._fill(
            PricingCard.CONTROLS,
            [
                PricingColumn.PROVIDER,
                PricingColumn.PRODUCTS,
                PricingColumn.PRICED,
                PricingColumn.QUOTE,
                PricingColumn.COMPUTE,
                PricingColumn.EGRESS,
                PricingColumn.FREE_TIERS,
            ],
            [
                [
                    provider(row.provider),
                    str(row.products),
                    self._share(row.priced),
                    self._share(row.quote),
                    self._number(row.compute),
                    self._number(row.egress),
                    str(row.free_tiers),
                ]
                for row in report.providers
            ],
        )
        self._fill(
            PricingCard.BLOCS,
            [
                PricingColumn.BLOC,
                PricingColumn.PRODUCTS,
                PricingColumn.PRICED,
                PricingColumn.QUOTE,
                PricingColumn.COMPUTE,
                PricingColumn.EGRESS,
            ],
            [
                [
                    row.bloc.value,
                    str(row.products),
                    self._share(row.priced),
                    self._share(row.quote),
                    self._number(row.compute),
                    self._number(row.egress),
                ]
                for row in report.blocs
            ],
        )
        self._fill(
            PricingCard.INDEX,
            [
                PricingColumn.PROVIDER,
                PricingColumn.MONTH,
                PricingColumn.INDEX,
                PricingColumn.COMPUTE,
                PricingColumn.MACHINES,
            ],
            [
                [
                    provider(row.provider),
                    row.month.isoformat()[:7],
                    f"{row.value:.0f}",
                    self._number(row.price),
                    str(row.machines),
                ]
                for row in report.index
            ],
        )
        self._fill(
            PricingCard.CHANGES,
            [
                PricingColumn.PROVIDER,
                PricingColumn.MONTH,
                PricingColumn.INCREASES,
                PricingColumn.DECREASES,
                PricingColumn.MEDIAN_CHANGE,
                PricingColumn.RESET,
            ],
            [
                [
                    provider(row.provider),
                    row.month.isoformat()[:7],
                    str(row.increases),
                    str(row.decreases),
                    self._share(row.median),
                    "yes" if row.reset else "",
                ]
                for row in report.changes
            ],
        )
        self._fill(
            PricingCard.REACTIONS,
            [PricingColumn.PAIR, PricingColumn.MONTHS, PricingColumn.LAG, PricingColumn.RHO, PricingColumn.LEADS],
            [
                [
                    f"{provider(row.first)} / {provider(row.second)}",
                    str(row.months),
                    str(row.lag) if row.lag is not None else self.MISSING,
                    self._number(row.rho, 2),
                    f"{self._number(row.first_leads, 3)} / {self._number(row.second_leads, 3)}",
                ]
                for row in report.reactions
            ],
        )
        self._fill(
            PricingCard.EVENTS,
            [
                PricingColumn.EVENT,
                PricingColumn.PROVIDER,
                PricingColumn.EU_CHANGE,
                PricingColumn.OTHER_CHANGE,
                PricingColumn.EFFECT,
            ],
            [
                [
                    row.event,
                    provider(row.provider),
                    self._number(row.eu_change, 3),
                    self._number(row.other_change, 3),
                    self._number(row.effect, 3),
                ]
                for row in report.events
            ],
        )
        self._fill(
            PricingCard.BACKTEST,
            [
                PricingColumn.PROVIDER,
                PricingColumn.MONTHS,
                PricingColumn.NAIVE,
                PricingColumn.DRIFT,
                PricingColumn.RATIO,
            ],
            [
                [
                    provider(row.provider),
                    str(row.forecasts),
                    self._number(row.naive),
                    self._number(row.drift),
                    self._number(row.ratio, 2),
                ]
                for row in report.backtests
            ],
        )

    def _on_outcome(self, generation: int, report: PricingReport) -> None:
        """Show an analysis, unless a later run was started.

        Args:
            generation (int): The number of the run.
            report (PricingReport): The analysis.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Pricing run %d dropped (last run %d).", generation, self.generation)
            return
        self.report = report
        self.run_button.setEnabled(True)
        self._show(report)
        self._draw(report)
        priced = str(self.profile_box.currentData() or "")
        self.summary.setText(
            f"{len(report.providers)} providers, {len(report.index)} index months, {len(report.changes)} months of "
            f"changes, latest month {report.month.isoformat() if report.month else self.MISSING}."
            + (
                f" The compute column, the index, the blocs, the reactions and the backtest follow the monthly cost of "
                f"the profile {priced!r} (US dollars per month), the changes and the EU egress events their own prices."
                if priced
                else ""
            )
        )
        self.logger.info("Price analysis shown: %d providers.", len(report.providers))

    def _on_error(self, error: StorageError) -> None:
        """Report a storage error.

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Pricing panel closed before its error was shown: %s", error)
            return
        self.logger.error("The price analysis failed: %s", error)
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
            for card in PricingCard
        ]
        return [overview, *cards]

    def run(self) -> None:
        """Run the analysis."""
        if self.config is None:
            self.logger.warning("No price analysis without its configuration.")
            self.summary.setText("The price-history configuration cannot be read: fix conf/analysis/pricing.yaml.")
            return
        self.generation += 1
        self.run_button.setEnabled(False)
        profile = self.profiles.get(str(self.profile_box.currentData() or ""))
        self.summary.setText(
            "Reading the price history, then measuring it (about a minute)..."
            if profile is None
            else f"Pricing the profile {profile.name!r} over the price history, then measuring it (a few minutes)..."
        )
        self.logger.debug("Running the price analysis (generation %d).", self.generation)
        self.loop.submit(
            partial(self._compute, self.config, profile),
            partial(self._on_outcome, self.generation),
            self._on_error,
        )

    def set_profiles(self, profiles: List[UsageProfile]) -> None:
        """Offer some usage profiles, keeping the one picked when still offered.

        Args:
            profiles (List[UsageProfile]): The profiles, by name.
        """
        current = str(self.profile_box.currentData() or "")
        self.profiles = {profile.name: profile for profile in profiles}
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        self.profile_box.addItem(self.NO_PROFILE, "")
        for profile in profiles:
            self.profile_box.addItem(profile.name, profile.name)
            self.profile_box.setItemData(self.profile_box.count() - 1, profile.description, Qt.ItemDataRole.ToolTipRole)
        found = self.profile_box.findData(current) if current else 0
        self.profile_box.setCurrentIndex(found if found >= 0 else 0)
        self.profile_box.blockSignals(False)
        self.logger.debug("%d usage profiles offered to the price analysis.", len(profiles))

    def refresh(self) -> None:
        """Mark the analysis stale (a dataset was written): the next run reads the prices again."""
        if self.report is not None:
            self.summary.setText("New data was crawled: run the analysis again to include it.")
        self.logger.debug("Price analysis marked stale.")
