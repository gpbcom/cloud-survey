from __future__ import annotations

# Standard Library Imports.
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtGui import QColor, QShowEvent
from PyQt6.QtWidgets import QVBoxLayout, QWidget

# First Party Imports.
from analytics.pricing.config_loader import PricingConfigLoader
from analytics.pricing.evolution.price_evolution import PriceEvolution
from analytics.pricing.exception import PricingError
from analytics.pricing.help_loader import PricingHelpLoader
from gui.analysis.evolution.prices.left_out_summary import LeftOutSummary
from gui.analysis.evolution.prices.price_evolution_controls import PriceEvolutionControls
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.history.chronology import Chronology
from models.history.timeline.notable_event import NotableEvent
from models.markets.charts.chart_line import ChartLine
from models.pricing.enums import PriceLineMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.evolution.results.price_evolution_line import PriceEvolutionLine
from models.pricing.evolution.results.price_evolution_result import PriceEvolutionResult
from models.pricing.evolution.results.priced_product import PricedProduct
from models.pricing.help.pricing_help import PricingHelp
from storage.exception import StorageError
from storage.storage import Storage


class PriceEvolutionPanel(QWidget):
    """The price evolution chart: the prices of providers and services over time, and of the equivalent services.

    Attributes:
        PALETTE (ClassVar[List[str]]): The colours of the prices of one service (Okabe-Ito, then Tol's muted).
        SHADES (ClassVar[List[int]]): The shades of a provider's colour for its next lines (lighter above 100,
            darker below).
        DOTS (ClassVar[int]): The most points of a line drawn with a dot on each (a long line is a plain curve).
        TEXT (ClassVar[int]): The longest key or label of a line.
        CHART_KEY (ClassVar[str]): The key of the chart (its zoom).
        theme (Theme): The application theme.
        loop (StorageLoop): The storage thread of the GUI.
        config (EvolutionConfig): The scope of the chart.
        controls (PriceEvolutionControls): The pickers (shown in the header of the card).
        chart (TimeSeriesChart): The chart.
        notes (LeftOutSummary): What the chart says, where its history comes from, and the services not drawn.
        requests (Dict[str, int]): The latest request of each kind (categories, services, regions, draw): a late
            answer to an older one is dropped.
        results (Dict[str, PriceEvolutionResult]): The results read, by query (a usage profile takes up to a minute
            to price), forgotten when the prices or the profiles change.
        loaded (bool): Whether the categories were read (at the first showing).
        logger (Logger): The panel logger.

    Notes:
        - Nothing is read before the panel is first shown: then the categories with priced services, the services of
          the providers and category picked, and their regions, each in the background.
        - Draw reads the prices of what is picked (`PriceEvolution.run`). Each line takes its provider's colour, a
          provider's next lines a shade of it, and the equivalent services are dashed. The hover of a line says
          its items and sources.
        - The events picked in the Leaders view are marked on the chart (`set_events`).
    """

    PALETTE: ClassVar[List[str]] = [
        "#0072b2",
        "#e69f00",
        "#009e73",
        "#d55e00",
        "#cc79a7",
        "#56b4e9",
        "#f0e442",
        "#882255",
        "#44aa99",
        "#999933",
        "#aa4499",
        "#999999",
    ]
    SHADES: ClassVar[List[int]] = [100, 145, 60, 175, 40]
    DOTS: ClassVar[int] = 24
    TEXT: ClassVar[int] = 120
    CHART_KEY: ClassVar[str] = "analysis/prices"

    def __init__(
        self,
        theme: Theme,
        loop: StorageLoop,
        config: Optional[EvolutionConfig] = None,
        help_texts: Optional[PricingHelp] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the panel, reading nothing until it is shown.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            config (Optional[EvolutionConfig]): The scope of the chart, that of `conf/analysis/pricing.yaml` by default.
            help_texts (Optional[PricingHelp]): The titles and tooltips of the controls, those of `conf/help.yaml` by
                default.
            logger (Optional[Logger]): The panel logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme, self.loop = theme, loop
        self.config = config if config is not None else self._config()
        self.controls = PriceEvolutionControls(theme, help_texts or self._help())
        self.chart = TimeSeriesChart(theme)
        self.notes = LeftOutSummary(theme, self.controls.help)
        self.requests: Dict[str, int] = {}
        self.results: Dict[str, PriceEvolutionResult] = {}
        self.loaded = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.chart, 1)
        layout.addWidget(self.notes)
        self.chart.set_message("Pick providers or services, then Draw.")
        self.controls.scope_changed.connect(self._load_services)
        self.controls.services_changed.connect(self._load_regions)
        self.controls.draw_requested.connect(self.draw)
        self.logger.debug("Price evolution panel built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _config(self) -> EvolutionConfig:
        """Read the scope of the chart.

        Returns:
            EvolutionConfig: That of `conf/analysis/pricing.yaml`, the defaults when it cannot be read.
        """
        try:
            return PricingConfigLoader(self.logger).load().evolution
        except PricingError as e:
            self.logger.error("The price evolution settings cannot be read, the defaults are used: %s", e)
            return EvolutionConfig()

    def _help(self) -> PricingHelp:
        """Read the titles and tooltips of the controls.

        Returns:
            PricingHelp: Those of `conf/help.yaml`, none when it cannot be read.
        """
        try:
            return PricingHelpLoader(self.logger).load()
        except PricingError as e:
            self.logger.error("The price evolution help cannot be read: %s", e)
            return PricingHelp()

    def _next(self, kind: str) -> int:
        """Number a new request of a kind.

        Args:
            kind (str): The kind of request.

        Returns:
            int: Its number.
        """
        self.requests[kind] = self.requests.get(kind, 0) + 1
        return self.requests[kind]

    def _stale(self, kind: str, number: int) -> bool:
        """Tell whether an answer is outdated, or the panel gone.

        Args:
            kind (str): The kind of request.
            number (int): The number of the request answered.

        Returns:
            bool: Whether the answer is dropped.
        """
        if sip.isdeleted(self) or self.requests.get(kind) != number:
            self.logger.debug("Outdated %s answer %d dropped.", kind, number)
            return True
        return False

    async def _read_categories(self, providers: List[CloudProvider], storage: Storage) -> List[Tuple[str, str, int]]:
        """Read the categories with priced services (storage thread).

        Args:
            providers (List[CloudProvider]): The providers, every provider when empty.
            storage (Storage): The open storage.

        Returns:
            List[Tuple[str, str, int]]: Each category's slug, name and priced services.
        """
        return await PriceEvolution(storage, self.config, logger=self.logger).categories(providers)

    async def _read_services(
        self, providers: List[CloudProvider], category: str, storage: Storage
    ) -> List[PricedProduct]:
        """Read the priced services of the providers and category picked (storage thread).

        Args:
            providers (List[CloudProvider]): The providers, every provider when empty.
            category (str): The category, every category when empty.
            storage (Storage): The open storage.

        Returns:
            List[PricedProduct]: The services.
        """
        return await PriceEvolution(storage, self.config, logger=self.logger).products(providers, category)

    async def _read_regions(self, ids: List[int], on_demand: bool, storage: Storage) -> List[str]:
        """Read the regions of the services picked (storage thread).

        Args:
            ids (List[int]): The services.
            on_demand (bool): Whether only the on-demand prices count.
            storage (Storage): The open storage.

        Returns:
            List[str]: The regions.
        """
        return await PriceEvolution(storage, self.config, logger=self.logger).regions(ids, on_demand)

    async def _read_prices(self, query: PriceEvolutionQuery, storage: Storage) -> PriceEvolutionResult:
        """Read the prices of what is picked (storage thread).

        Args:
            query (PriceEvolutionQuery): What is drawn.
            storage (Storage): The open storage.

        Returns:
            PriceEvolutionResult: The lines.
        """
        return await PriceEvolution(storage, self.config, logger=self.logger).run(query)

    def _load_categories(self) -> None:
        """Read the categories with priced services."""
        number = self._next("categories")
        self.logger.debug("Reading the categories with priced services.")
        self.loop.submit(
            partial(self._read_categories, []),
            partial(self._on_categories, number),
            partial(self._on_error, "categories", number),
        )

    def _on_categories(self, number: int, categories: List[Tuple[str, str, int]]) -> None:
        """Offer the categories (GUI thread).

        Args:
            number (int): The request answered.
            categories (List[Tuple[str, str, int]]): Each category's slug, name and priced services.
        """
        if self._stale("categories", number):
            return
        self.controls.set_categories(categories, self.config.default_category)

    def _load_services(self) -> None:
        """Read the priced services of the providers and category picked."""
        number = self._next("services")
        providers, category = self.controls.picked_providers(), self.controls.category()
        self.logger.debug("Reading the priced services of %d providers in %r.", len(providers), category)
        self.loop.submit(
            partial(self._read_services, providers, category),
            partial(self._on_services, number),
            partial(self._on_error, "services", number),
        )

    def _on_services(self, number: int, products: List[PricedProduct]) -> None:
        """Offer the services (GUI thread).

        Args:
            number (int): The request answered.
            products (List[PricedProduct]): The services.
        """
        if self._stale("services", number):
            return
        self.controls.set_services(products)

    def _load_regions(self) -> None:
        """Read the regions of the services picked."""
        number = self._next("regions")
        ids = self.controls.services.picked_ids()
        self.loop.submit(
            partial(self._read_regions, ids, self.controls.on_demand_box.isChecked()),
            partial(self._on_regions, number),
            partial(self._on_error, "regions", number),
        )

    def _on_regions(self, number: int, regions: List[str]) -> None:
        """Offer the regions (GUI thread).

        Args:
            number (int): The request answered.
            regions (List[str]): The regions.
        """
        if self._stale("regions", number):
            return
        self.controls.set_regions(regions)

    def _label(self, line: PriceEvolutionLine, mode: PriceLineMode) -> str:
        """Name a line in the legend.

        Args:
            line (PriceEvolutionLine): The line.
            mode (PriceLineMode): What the lines show.

        Returns:
            str: Its provider and label (the label alone for the prices of one service).
        """
        if mode is PriceLineMode.DETAIL:
            return line.label[: self.TEXT]
        return f"{self.theme.provider_label(line.provider)} · {line.label}"[: self.TEXT]

    def _colors(self, result: PriceEvolutionResult) -> List[str]:
        """Colour the lines: each provider its colour, its next lines a shade of it, the palette for one service.

        Args:
            result (PriceEvolutionResult): The lines.

        Returns:
            List[str]: The colour of each line, in order.
        """
        if result.mode is PriceLineMode.DETAIL:
            return [self.PALETTE[index % len(self.PALETTE)] for index in range(len(result.lines))]
        seen: Dict[CloudProvider, int] = {}
        colors: List[str] = []
        for line in result.lines:
            rank = seen.get(line.provider, 0)
            seen[line.provider] = rank + 1
            base = QColor(self.theme.PROVIDER_COLORS.get(line.provider, self.PALETTE[0]))
            shade = self.SHADES[rank % len(self.SHADES)]
            color = base if shade == 100 else (base.lighter(shade) if shade > 100 else base.darker(200 - shade))
            colors.append(color.name())
        return colors

    def _on_result(self, number: int, result: PriceEvolutionResult) -> None:
        """Draw the lines (GUI thread).

        Args:
            number (int): The request answered.
            result (PriceEvolutionResult): The lines.
        """
        if self._stale("draw", number):
            return
        self.controls.draw_button.setEnabled(True)
        self.notes.show_result(result.message if result.lines else "", result.sources, result.left_out)
        if not result.lines:
            self.chart.set_message(result.message or "Nothing to draw for what is picked.")
            self.logger.warning("No price line to draw.")
            return
        lines = [
            ChartLine(
                key=line.key[: self.TEXT],
                label=self._label(line, result.mode),
                color=color,
                dashed=line.equivalent,
                dots=len(line.points) <= self.DOTS,
                points=line.points,
                note=line.note or None,
            )
            for line, color in zip(result.lines, self._colors(result), strict=True)
        ]
        self.chart.set_data(lines, [], result.unit, False, True, self.CHART_KEY)
        self.logger.info("Price evolution drawn: %d lines in %s.", len(lines), result.unit)

    def _remember(self, number: int, key: str, result: PriceEvolutionResult) -> None:
        """Keep a result read, then draw it (GUI thread).

        Args:
            number (int): The request answered.
            key (str): What was asked.
            result (PriceEvolutionResult): The lines.
        """
        self.results[key] = result
        self._on_result(number, result)

    def _on_error(self, kind: str, number: int, error: StorageError) -> None:
        """Say that a read failed (GUI thread).

        Args:
            kind (str): The kind of request.
            number (int): The request.
            error (StorageError): Why.

        Notes:
            The services are read only once the categories are offered: when the categories cannot be read, the
            services of every category are read anyway, so that the service picker is never left empty.
        """
        if self._stale(kind, number):
            return
        self.controls.draw_button.setEnabled(True)
        self.logger.error("The price evolution %s cannot be read: %s", kind, error)
        self.chart.set_message(f"The prices cannot be read: {error}")
        if kind == "categories":
            self.logger.warning("No category offered: reading the priced services of every category.")
            self._load_services()

    ############################
    # Publicly Exposed Methods #
    ############################

    def showEvent(self, event: Optional[QShowEvent]) -> None:
        """Read the categories the first time the panel is shown.

        Args:
            event (Optional[QShowEvent]): The show event.
        """
        super().showEvent(event)
        if not self.loaded:
            self.loaded = True
            self.logger.debug("Price evolution panel shown first: reading its pickers.")
            self._load_categories()

    def draw(self) -> None:
        """Read the prices of what is picked, then draw them."""
        query = self.controls.query()
        if not query.product_ids and not query.providers and query.profile is None:
            self.logger.warning("Nothing picked to draw.")
            self.chart.set_message("Pick at least a provider, a service or a usage profile, then Draw.")
            return
        number = self._next("draw")
        key = query.model_dump_json()
        cached = self.results.get(key)
        if cached is not None:
            self.logger.debug("Price evolution drawn from the results already read.")
            self._on_result(number, cached)
            return
        self.controls.draw_button.setEnabled(False)
        self.chart.set_message(
            "Pricing the profile over the stored history (up to a minute)…"
            if query.profile is not None
            else "Reading the prices…"
        )
        self.loop.submit(
            partial(self._read_prices, query),
            partial(self._remember, number, key),
            partial(self._on_error, "draw", number),
        )

    def clear_results(self) -> None:
        """Forget the results read (the prices or the profiles changed)."""
        if self.results:
            self.logger.info("%d price evolution results forgotten.", len(self.results))
        self.results.clear()

    def set_profiles(self, profiles: Sequence[UsageProfile]) -> None:
        """Offer the usage profiles, forgetting the results read for the former ones.

        Args:
            profiles (Sequence[UsageProfile]): The profiles, by name.
        """
        self.controls.set_profiles(profiles)
        self.clear_results()

    def set_events(self, events: Sequence[NotableEvent], chronology: Optional[Chronology]) -> None:
        """Mark the events picked in the Leaders view on the chart.

        Args:
            events (Sequence[NotableEvent]): The events.
            chronology (Optional[Chronology]): Names their companies in the tooltips.
        """
        self.logger.debug("%d events marked on the price chart.", len(events))
        self.chart.set_events(events, chronology)
