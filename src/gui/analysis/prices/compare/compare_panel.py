from __future__ import annotations

# Standard Library Imports.
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QColor, QShowEvent
from PyQt6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget

# First Party Imports.
from analytics.pricing.compare.price_comparison import PriceComparison, StoredRegions
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.costing.assumptions_store import AssumptionsStore
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.evolution.price_evolution import PriceEvolution
from analytics.pricing.exception import PricingError
from analytics.pricing.file_loader import PricingFileLoader
from conf import GROWTH_SCENARIOS_PATH, PRICE_REGIONS_PATH
from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.drivers.charts.driver_bar_chart import DriverBar, DriverBarChart
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.analysis.prices.assumptions.assumptions_dialog import AssumptionsDialog
from gui.analysis.prices.compare.compare_controls import CompareControls
from gui.analysis.prices.compare.provider_notes import ProviderNotes
from gui.analysis.prices.glossary.definition_html import DefinitionHtml
from gui.analysis.prices.layout.chart_drawer import ChartDrawer
from gui.analysis.prices.layout.chart_legend import ChartLegend
from gui.analysis.prices.layout.collapsible_bar import CollapsibleBar
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.markets.charts.chart_line import ChartLine
from models.pricing.assumptions.assumption_set import AssumptionSet
from models.pricing.compare.compare_query import CompareQuery
from models.pricing.compare.compare_result import CompareResult
from models.pricing.enums import CompareMode, ConfigurationKind, PriceIndicator, PriceValueMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.results.priced_product import PricedProduct
from models.pricing.growth.growth_catalog import GrowthCatalog
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.location.region_catalog import RegionCatalog
from storage.exception import StorageError
from storage.storage import Storage

type CompareOutcome = Tuple[StoredRegions, CompareResult]
type AssumptionsRead = Tuple[AssumptionSet, List[UsageProfile]]


class ComparePanel(QWidget):
    """The Compare mode: the providers compared on a use case, on equivalent services or over a company's growth.

    Attributes:
        CHART_HEIGHT (ClassVar[int]): The least height of the chart.
        COLUMNS (ClassVar[List[Tuple[str, Optional[PriceIndicator]]]]): The table's columns and their indicators.
        glossary_requested (pyqtSignal): Emitted with an indicator's key when its definition is asked for.
        theme (Theme): The application theme.
        loop (StorageLoop): Runs the database reads off the GUI thread.
        help (PricingHelp): The tooltips and the definitions.
        writer (DefinitionHtml): Writes the definitions of the table headers.
        config (EvolutionConfig): The scope of the price charts.
        catalog (RegionCatalog): Where the countries and the regions are.
        growth (GrowthCatalog): The growth scenarios.
        controls (CompareControls): The pickers.
        bar (CollapsibleBar): The pickers, foldable into a one-line summary.
        chart (TimeSeriesChart): The comparison, a line per provider (or region), the legend at its right.
        LOG_RATIO (ClassVar[float]): The ratio of the largest to the smallest value past which the axis is logarithmic
            (an outlier would flatten every other line).
        notes (QLabel): What could not be read (the configuration, the pickers), hidden while empty.
        details (ProviderNotes): The ranking, a tab per provider, and the providers left out.
        table (ReportTable): Every number of the comparison.
        bars (DriverBarChart): The configurations of an optimisation: a bar per provider (its best), a whisker to its
            90th-percentile pick, a diamond at its median pick.
        bars_legend (ChartLegend): What the bars, whiskers and diamonds are.
        charts (QStackedWidget): The time chart, or the bars of an optimisation.
        drawer (ChartDrawer): The chart over its table and the details (two tabs folded behind one toggle, a
            one-line summary of the details beside it).
        stored (StoredRegions): The stored regions of each provider, read at the first comparison.
        generation (int): The number of the latest comparison (a late answer to an earlier one is dropped).
        loaded (bool): Whether the categories were read (at the first showing).
        logger (Logger): The panel logger.

    Notes:
        - Each comparison runs in the background (`PriceComparison.run`): the usage assumptions are read from the
          database first (seeded from the shipped file), the stored regions once.
        - The line of a provider takes its colour, its regions (by region) a shade of it, and a projected month, an
          equivalent service, dashed. Hovering the chart lists the value of every line at that month.
    """

    CHART_HEIGHT: ClassVar[int] = 420
    LOG_RATIO: ClassVar[float] = 50.0
    COLUMNS: ClassVar[List[Tuple[str, Optional[PriceIndicator]]]] = [
        ("Line", None),
        ("Regions chosen", None),
        ("Distance (km)", PriceIndicator.REGION_DISTANCE),
        ("Zones", None),
        ("First month", None),
        ("Latest value", PriceIndicator.WORKLOAD_COST),
        ("Reference index", PriceIndicator.REFERENCE_INDEX),
        ("Free tiers saved", PriceIndicator.FREE_SAVED),
        ("Total spent", PriceIndicator.CUMULATIVE_COST),
        ("Where it comes from", None),
    ]

    glossary_requested = pyqtSignal(str)

    def __init__(
        self, theme: Theme, loop: StorageLoop, help_texts: PricingHelp, logger: Optional[Logger] = None
    ) -> None:
        """Build the panel, reading nothing until it is shown.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): Runs the database reads off the GUI thread.
            help_texts (PricingHelp): The tooltips and the definitions.
            logger (Optional[Logger]): The panel logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme, self.loop, self.help = theme, loop, help_texts
        self.writer = DefinitionHtml(theme)
        self.config, self.catalog, self.growth, problems = self._configuration()
        self.controls = CompareControls(theme, help_texts)
        self.controls.set_countries(self.catalog.countries)
        self.controls.set_scenarios(self.growth.scenarios)
        self.bar = CollapsibleBar("Compare", self.controls)
        self.chart = TimeSeriesChart(theme)
        self.chart.set_legend_side(True)
        self.chart.setMinimumHeight(self.CHART_HEIGHT)
        self.chart.set_message("Pick what to compare and where the company is, then Compare.")
        self.notes = QLabel(" ".join(problems))
        self.notes.setObjectName("muted")
        self.notes.setWordWrap(True)
        self.details = ProviderNotes(theme, help_texts, self.logger)
        self.table = ReportTable(fitted=False)
        self.bars = DriverBarChart(theme, False)
        self.bars_legend = ChartLegend()
        bars_box = QWidget()
        bars_layout = QVBoxLayout(bars_box)
        bars_layout.setContentsMargins(0, 0, 0, 0)
        bars_layout.addWidget(self.bars)
        bars_layout.addWidget(self.bars_legend)
        bars_layout.addStretch(1)
        self.charts = QStackedWidget()
        self.charts.addWidget(self.chart)
        self.charts.addWidget(bars_box)
        self.drawer = ChartDrawer(self.charts, self.table, self.details, "Details per provider", self.logger)
        self.stored: StoredRegions = {}
        self.generation = 0
        self.loaded = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.bar)
        layout.addWidget(self.drawer, 1)
        layout.addWidget(self.notes)
        self.notes.setHidden(not self.notes.text())
        self.controls.draw_requested.connect(self.draw)
        self.controls.glossary_requested.connect(self.glossary_requested)
        self.controls.assumptions_requested.connect(self.open_assumptions)
        self.controls.services_wanted.connect(self._load_services)
        self.bar.set_summary(self.controls.summary())
        self.logger.debug("Compare panel built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _say(self, text: str) -> None:
        """Say what could not be read under the chart, the line hidden while there is nothing to say.

        Args:
            text (str): What could not be read, empty when everything was.
        """
        self.notes.setText(text)
        self.notes.setHidden(not text)

    def _configuration(self) -> Tuple[EvolutionConfig, RegionCatalog, GrowthCatalog, List[str]]:
        """Read the scope of the charts, the regions and the growth scenarios.

        Returns:
            Tuple[EvolutionConfig, RegionCatalog, GrowthCatalog, List[str]]: Each, empty when it cannot be read, and
                what could not be read.
        """
        problems: List[str] = []
        files = PricingFileLoader(self.logger)
        try:
            config = PricingConfigLoader(self.logger).load().evolution
        except PricingError as e:
            self.logger.error("The price chart scope cannot be read: %s", e)
            config, problems = EvolutionConfig(), [*problems, str(e)]
        try:
            catalog = files.load(RegionCatalog, PRICE_REGIONS_PATH)
        except PricingError as e:
            self.logger.error("The region catalogue cannot be read: %s", e)
            catalog, problems = RegionCatalog(), [*problems, str(e)]
        try:
            growth = files.load(GrowthCatalog, GROWTH_SCENARIOS_PATH)
        except PricingError as e:
            self.logger.error("The growth scenarios cannot be read: %s", e)
            growth, problems = GrowthCatalog(), [*problems, str(e)]
        return config, catalog, growth, problems

    async def _compare(self, query: CompareQuery, storage: Storage) -> CompareOutcome:
        """Compare the providers (in the storage thread).

        Args:
            query (CompareQuery): The comparison asked.
            storage (Storage): The open storage.

        Returns:
            CompareOutcome: The stored regions and the comparison.

        Raises:
            StorageError: If the database cannot be read.
        """
        assumptions = await AssumptionsStore(storage).load()
        comparison = PriceComparison(storage, self.config, self.catalog, self.growth, assumptions)
        stored = self.stored or await comparison.stored_regions()
        profiles = {profile.name: profile for profile in await storage.usage_profiles.list()}
        return stored, await comparison.run(query, profiles, stored)

    def _color(self, provider: CloudProvider, shade: int) -> str:
        """Get the colour of a line.

        Args:
            provider (CloudProvider): Its provider.
            shade (int): Its rank among the provider's lines (0 the first).

        Returns:
            str: The provider's colour, lighter or darker for its next lines.
        """
        base = QColor(self.theme.PROVIDER_COLORS.get(provider, self.theme.ACCENT))
        factors = [100, 140, 70, 170, 55]
        factor = factors[shade % len(factors)]
        return (base.lighter(factor) if factor >= 100 else base.darker(200 - factor)).name()

    def _lines(self, result: CompareResult) -> List[ChartLine]:
        """Make the chart lines of a comparison.

        Args:
            result (CompareResult): The comparison.

        Returns:
            List[ChartLine]: A line per provider (or region), in the provider's colour.
        """
        ranks: Dict[CloudProvider, int] = {}
        lines: List[ChartLine] = []
        for line in result.lines:
            projected = line.dashed and line.key.endswith("|projected")
            shade = max(ranks.get(line.provider, 1) - 1, 0) if projected else ranks.get(line.provider, 0)
            if not projected:
                ranks[line.provider] = shade + 1
            name = self.theme.PROVIDER_LABELS.get(line.provider, line.provider.value)
            label = line.label.replace(line.provider.value, name, 1)
            lines.append(
                ChartLine(
                    key=line.key,
                    label=(f"{label} · {line.region}" if line.region else label)[:120],
                    color=self._color(line.provider, shade),
                    dashed=line.dashed,
                    points=line.points,
                    note=line.note or None,
                )
            )
        return lines

    def _number(self, value: Optional[float], digits: int = 2) -> str:
        """Print a figure.

        Args:
            value (Optional[float]): The figure.
            digits (int): The decimals.

        Returns:
            str: The figure, `-` when missing.
        """
        return "-" if value is None else f"{value:,.{digits}f}"

    def _tone(self, indicator: Optional[PriceIndicator], value: Optional[float]) -> Optional[str]:
        """Get the colour of a cell from its indicator's scale.

        Args:
            indicator (Optional[PriceIndicator]): The indicator of the column.
            value (Optional[float]): The value of the cell.

        Returns:
            Optional[str]: The colour of its reading, `None` without scale.
        """
        definition = self.help.indicator(indicator.value) if indicator else None
        if definition is None or not definition.scale or value is None:
            return None
        return self.theme.TONE_COLORS[definition.tone(value)]

    def _fill(self, result: CompareResult, query: CompareQuery) -> None:
        """Fill the table of a comparison.

        Args:
            result (CompareResult): The comparison.
            query (CompareQuery): The comparison asked.
        """
        choices = {choice.provider: choice for choice in result.choices}
        growth = {line.provider: line for line in result.growth}
        rows: List[List[str]] = []
        colors: List[List[Optional[str]]] = []
        for line in result.lines:
            choice = choices.get(line.provider)
            latest = line.points[-1][1] if line.points else None
            index = latest if result.value_mode == PriceValueMode.REFERENCE_INDEX else None
            absolute = None if index is not None else latest
            grown = growth.get(line.provider)
            total = grown.cumulative[-1][1] if grown and grown.cumulative else None
            name = self.theme.PROVIDER_LABELS.get(line.provider, line.provider.value)
            rows.append(
                [
                    line.label.replace(line.provider.value, name, 1),
                    line.region or (choice.label if choice else ""),
                    self._number(choice.distance_km if choice else None, 0),
                    str(choice.zones) if choice else "-",
                    f"{line.points[0][0]:%Y-%m}" if line.points else "-",
                    self._number(absolute),
                    self._number(index, 1),
                    self._number(grown.free_saved if grown else None, 0),
                    self._number(total, 0),
                    line.note,
                ]
            )
            colors.append(
                [
                    None,
                    None,
                    self._tone(PriceIndicator.REGION_DISTANCE, choice.distance_km if choice else None),
                    None,
                    None,
                    None,
                    self._tone(PriceIndicator.REFERENCE_INDEX, index),
                    None,
                    None,
                    None,
                ]
            )
        headers = [title for title, _ in self.COLUMNS]
        tooltips = []
        for title, indicator in self.COLUMNS:
            definition = self.help.indicator(indicator.value) if indicator else None
            tooltips.append(self.writer.tooltip(definition) if definition else title)
        self.table.fill(headers, tooltips, rows, colors)
        self.drawer.refresh()
        self.logger.debug("Comparison table filled: %d rows (%s).", len(rows), query.mode.value)

    def _spread_bars(self, result: CompareResult) -> List[DriverBar]:
        """Make the bars of an optimisation: each provider's best, whisker to its 90th-percentile pick.

        Args:
            result (CompareResult): The optimisation.

        Returns:
            List[DriverBar]: A bar per provider, cheapest first.
        """
        by_provider: Dict[CloudProvider, Dict[ConfigurationKind, float]] = {}
        for configuration in result.configurations:
            totals = by_provider.setdefault(configuration.provider, {})
            totals.setdefault(configuration.kind, configuration.total_usd)
        bars: List[DriverBar] = []
        for provider, totals in sorted(by_provider.items(), key=lambda pair: pair[1].get(ConfigurationKind.BEST, 0.0)):
            best = totals.get(ConfigurationKind.BEST, 0.0)
            median, p90 = totals.get(ConfigurationKind.MEDIAN), totals.get(ConfigurationKind.P90)
            tooltip = (
                f"<b>{self.theme.PROVIDER_LABELS.get(provider, provider.value)}</b><br>best {best:,.2f} $/month"
                + (f"<br>median pick {median:,.2f} $/month" if median is not None else "")
                + (f"<br>90th-percentile pick {p90:,.2f} $/month" if p90 is not None else "")
            )
            label = self.theme.PROVIDER_LABELS.get(provider, provider.value)
            bars.append((label, best, best, p90, self._color(provider, 0), tooltip, median))
        return bars

    def _fill_configurations(self, result: CompareResult) -> None:
        """Fill the table with every configuration of an optimisation.

        Args:
            result (CompareResult): The optimisation.
        """
        headers = ["Provider", "Rank", "Kind", "Method", "$ a month", "Gap to the best", "Offers"]
        definition = self.help.indicator(PriceIndicator.CONFIGURATION_GAP.value)
        tooltips = [*headers[:5], self.writer.tooltip(definition) if definition else headers[5], headers[6]]
        rows = [
            [
                self.theme.PROVIDER_LABELS.get(found.provider, found.provider.value),
                str(found.rank),
                found.kind.value,
                found.method.value,
                f"{found.total_usd:,.2f}",
                f"{found.gap:+.1%}",
                " · ".join(f"{item.label}: {item.offer}" for item in found.items),
            ]
            for found in result.configurations
        ]
        colors: List[List[Optional[str]]] = []
        for found in result.configurations:
            tone = self.theme.TONE_COLORS[definition.tone(found.gap)] if definition else None
            colors.append([None, None, None, None, None, tone, None])
        self.table.fill(headers, tooltips, rows, colors)
        self.drawer.refresh()
        self.logger.debug("Optimisation table filled: %d configurations.", len(rows))

    def _show_optimisation(self, result: CompareResult) -> None:
        """Draw an optimisation: the spread bars, the table of every configuration, a tab per provider.

        Args:
            result (CompareResult): The optimisation.
        """
        bars = self._spread_bars(result)
        message = result.notes[0] if result.notes else "No configuration: no offer matches every item."
        self.bars.set_bars(bars, message=message)
        self.bars_legend.set_entries(
            [
                (self._color(found.provider, 0), self.theme.PROVIDER_LABELS.get(found.provider, found.provider.value))
                for found in result.configurations
            ]
            + [
                (
                    self.theme.TEXT_MUTED,
                    "bar: the best set · whisker: up to the 90th-percentile pick · ◆ the median pick",
                )
            ]
        )
        self.charts.setCurrentIndex(1)
        self._fill_configurations(result)
        self.details.set_configurations(result)
        self.drawer.set_summary(
            f"{len(bars)} providers optimised · {len(result.notes)} notes · the details: each provider's best set, "
            "its alternatives and its spread"
        )
        self.logger.info("Optimisation drawn: %d providers, %d configurations.", len(bars), len(result.configurations))

    def _on_outcome(self, generation: int, query: CompareQuery, outcome: CompareOutcome) -> None:
        """Draw a comparison.

        Args:
            generation (int): The number of the comparison.
            query (CompareQuery): The comparison asked.
            outcome (CompareOutcome): The stored regions and the comparison.
        """
        if sip.isdeleted(self):
            self.logger.warning("Compare panel closed before its comparison was drawn.")
            return
        if generation != self.generation:
            self.logger.debug("Comparison %d dropped: a later one was asked.", generation)
            return
        self.stored, result = outcome
        self.controls.set_regions(self.stored)
        self.controls.draw_button.setEnabled(True)
        if query.mode == CompareMode.OPTIMISE:
            self._show_optimisation(result)
            return
        self.charts.setCurrentIndex(0)
        lines = self._lines(result)
        if not lines:
            self.chart.set_message(result.notes[0] if result.notes else "Nothing to compare: no price matches.")
        absolute = result.value_mode == PriceValueMode.ABSOLUTE
        values = [value for line in result.lines for _, value in line.points if value > 0]
        log_y = bool(values) and max(values) / min(values) > self.LOG_RATIO
        self.chart.set_data(lines, [], result.unit, log_y, absolute and not log_y, f"compare/{query.mode.value}")
        self._fill(result, query)
        self.details.set_result(result)
        drawn = len({line.provider for line in result.lines})
        eligible = len([choice for choice in result.choices if choice.eligible()])
        self.drawer.set_summary(
            f"{drawn} providers drawn of {eligible} with a region allowed"
            f"{' · logarithmic axis (values span over ' + format(self.LOG_RATIO, 'g') + '×)' if log_y else ''}"
            " · the details: the ranking, a tab per provider, the providers left out"
        )
        self._say("")
        self.logger.info("Comparison drawn: %d lines, %d notes (%s).", len(lines), len(result.notes), query.mode.value)

    def _on_error(self, generation: int, error: StorageError) -> None:
        """Say that a comparison failed.

        Args:
            generation (int): The number of the comparison.
            error (StorageError): What went wrong.
        """
        if sip.isdeleted(self):
            self.logger.warning("Compare panel closed before its error was shown: %s", error)
            return
        if generation != self.generation:
            return
        self.controls.draw_button.setEnabled(True)
        self.logger.error("The comparison cannot be read: %s", error)
        self.chart.set_message(f"The comparison cannot be read: {error}")

    def _load_categories(self) -> None:
        """Read the categories with priced services (at the first showing)."""
        self.loop.submit(self._read_categories, self._on_categories, self._on_load_error)

    async def _read_categories(self, storage: Storage) -> List[Tuple[str, str, int]]:
        """Read the categories with priced services (in the storage thread).

        Args:
            storage (Storage): The open storage.

        Returns:
            List[Tuple[str, str, int]]: The key, title and services of each category.

        Raises:
            StorageError: If they cannot be read.
        """
        return await PriceEvolution(storage, self.config).categories([])

    def _on_categories(self, categories: List[Tuple[str, str, int]]) -> None:
        """Offer the categories read.

        Args:
            categories (List[Tuple[str, str, int]]): The key, title and services of each category.
        """
        if sip.isdeleted(self):
            return
        self.controls.set_categories(categories)
        self.logger.info("%d categories offered to the comparison.", len(categories))

    def _load_services(self, category: str) -> None:
        """Read the services of a category, for the equivalents.

        Args:
            category (str): The category.
        """
        self.logger.debug("Reading the services of %s for the equivalents.", category)
        self.loop.submit(partial(self._read_services, category), self._on_services, self._on_load_error)

    async def _read_services(self, category: str, storage: Storage) -> List[PricedProduct]:
        """Read the services of a category (in the storage thread).

        Args:
            category (str): The category.
            storage (Storage): The open storage.

        Returns:
            List[PricedProduct]: Its services.

        Raises:
            StorageError: If they cannot be read.
        """
        return await PriceEvolution(storage, self.config).products([], category)

    def _on_services(self, products: List[PricedProduct]) -> None:
        """Offer the services read.

        Args:
            products (List[PricedProduct]): The services of the category.
        """
        if sip.isdeleted(self):
            return
        self.controls.set_services(products)
        self.logger.debug("%d services offered for the equivalents.", len(products))

    def _on_load_error(self, error: StorageError) -> None:
        """Say that the pickers could not be filled.

        Args:
            error (StorageError): What went wrong.
        """
        if sip.isdeleted(self):
            return
        self.logger.error("The pickers of the comparison cannot be filled: %s", error)
        self._say(f"The categories or services cannot be read: {error}")

    async def _read_assumptions(self, storage: Storage) -> AssumptionsRead:
        """Read the usage assumptions in force and the profiles (in the storage thread).

        Args:
            storage (Storage): The open storage.

        Returns:
            AssumptionsRead: The assumptions and the profiles.

        Raises:
            StorageError: If they cannot be read.
        """
        assumptions = await AssumptionsStore(storage).load()
        return assumptions, await storage.usage_profiles.list()

    def _on_assumptions(self, read: AssumptionsRead) -> None:
        """Open the usage assumptions panel.

        Args:
            read (AssumptionsRead): The assumptions in force and the profiles.
        """
        if sip.isdeleted(self):
            return
        assumptions, profiles = read
        dialog = AssumptionsDialog(self.loop, assumptions, profiles, UsageQuantifier(self.config.durations), self)
        dialog.saved.connect(lambda: self.bar.set_summary(self.controls.summary()))
        self.logger.info("Usage assumptions panel opened: %d profiles.", len(profiles))
        dialog.exec()

    ############################
    # Publicly Exposed Methods #
    ############################

    def draw(self) -> None:
        """Compare what is picked, in the background."""
        query = self.controls.query()
        self.generation += 1
        generation = self.generation
        self.bar.set_summary(self.controls.summary())
        self.controls.draw_button.setEnabled(False)
        waiting = "Reading every stage's prices (a minute or two)…" if query.mode == CompareMode.GROWTH else "Reading…"
        self.chart.set_message(waiting)
        self.chart.set_data([], [], "", False, True, f"compare/{query.mode.value}")
        self.logger.info("Comparison %d asked: %s.", generation, self.controls.summary())
        self.loop.submit(
            partial(self._compare, query),
            partial(self._on_outcome, generation, query),
            partial(self._on_error, generation),
        )

    def open_assumptions(self) -> None:
        """Open the usage assumptions panel, once the assumptions in force are read."""
        self.logger.debug("Reading the usage assumptions for their panel.")
        self.loop.submit(self._read_assumptions, self._on_assumptions, self._on_load_error)

    def set_profiles(self, profiles: Sequence[UsageProfile]) -> None:
        """Offer the usage profiles (the use cases).

        Args:
            profiles (Sequence[UsageProfile]): The profiles.
        """
        self.controls.set_profiles(profiles)
        self.bar.set_summary(self.controls.summary())

    def showEvent(self, event: Optional[QShowEvent]) -> None:
        """Read the categories at the first showing (Qt override).

        Args:
            event (Optional[QShowEvent]): The show event.
        """
        super().showEvent(event)
        if not self.loaded:
            self.loaded = True
            self._load_categories()
