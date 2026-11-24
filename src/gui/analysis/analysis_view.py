from __future__ import annotations

# Standard Library Imports.
from functools import partial
from logging import Logger, getLogger
from typing import ClassVar, FrozenSet, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QVBoxLayout, QWidget

# First Party Imports.
from analytics.pipeline.companies.company_links import CompanyLinks
from gui.analysis.cards.results_card import ResultsCard
from gui.analysis.compounding.compounding_panel import CompoundingPanel
from gui.analysis.drivers.drivers_panel import DriversPanel
from gui.analysis.ecosystems.ecosystems_panel import EcosystemsPanel
from gui.analysis.evolution.evolution_card import EvolutionCard
from gui.analysis.evolution.former_charts import FormerCharts
from gui.analysis.evolution.prices.price_evolution_panel import PriceEvolutionPanel
from gui.analysis.financials.financials_panel import CompanyFinancialsPanel
from gui.analysis.history.history_panel import HistoryPanel
from gui.analysis.markets.markets_panel import MarketsPanel
from gui.analysis.niches.niches_panel import NichesPanel
from gui.analysis.pricing.pricing_panel import PricingPanel
from gui.charts.panels.chart_panel import ChartPanel
from gui.charts.panels.stored_chart_controller import StoredChartController
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.charts.sections.section.chart_section import ChartSection
from gui.charts.sections.section.sections_toolbar import SectionsToolbar
from gui.layout.panes.section_stack import SectionStack
from gui.prices.profiles.profile_catalog import ProfileCatalog
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.companies.enums import CompanyIndicator
from models.curated.records.catalogue_set import CatalogueSet
from models.storage.enums import DatasetKind
from models.trends.chart_axes import ChartAxes
from models.trends.enums import ChartPreset, ChartScope, SeriesGrouping
from models.trends.trend_result import TrendResult


class AnalysisView(QWidget):
    """Cross-dataset analysis: competitive positioning, rank races and geopolitical mixes of the cloud providers.

    Attributes:
        EVOLUTION_KEY (ClassVar[str]): The key of the merged card of the market and price evolution.
        EVOLUTION_TITLE (ClassVar[str]): Its title.
        LEADERS_KEY (ClassVar[str]): The key of its view of the leaders.
        PRICES_KEY (ClassVar[str]): The key of its view of the prices.
        DRIVERS_KEY (ClassVar[str]): The key of the rise drivers card.
        DRIVERS_TITLE (ClassVar[str]): Its title.
        COMPOUNDING_KEY (ClassVar[str]): The key of the service compounding card.
        COMPOUNDING_TITLE (ClassVar[str]): Its title.
        NICHES_KEY (ClassVar[str]): The key of the niche dynamics card.
        NICHES_TITLE (ClassVar[str]): Its title.
        ECOSYSTEMS_KEY (ClassVar[str]): The key of the ecosystem cooperation card.
        ECOSYSTEMS_TITLE (ClassVar[str]): Its title.
        PRICING_KEY (ClassVar[str]): The key of the price history card.
        PRICING_TITLE (ClassVar[str]): Its title.
        FIGURES_HEIGHT (ClassVar[int]): The smallest height of the latest company figures under the chart, in pixels.
        CHARTS (ClassVar[Tuple[Tuple[str, ChartScope, ChartPreset], ...]]): The key, scope and first ready-made chart
            of the configurable chart of the merged card: one chart comparing the datasets, drawing every y metric
            ticked.
        theme (Theme): The application theme.
        store (ChartStateStore): The store of the chart states.
        panels (List[ChartPanel]): The configurable chart (one).
        controllers (List[StoredChartController]): Read the data of the chart.
        trends (QSplitter): The view of the chart: the chart over the latest company figures (shown while a company
            metric is drawn).
        links (CompanyLinks): The parent company of each provider (the companies of the company figures).
        former (FormerCharts): The charts saved in the former tabs of the merged card, offered by the chart.
        sections (SectionsToolbar): Expands or collapses every chart of the view.
        evolution (EvolutionCard): The merged card's views: the configurable chart (with the company financials), the
            leaders and the prices.
        evolution_section (ChartSection): The merged card.
        history (HistoryPanel): The leaders of digital infrastructure since 1964 (the chart, its notable events and
            the chronology).
        leaders (QSplitter): The view of the leaders: their chart over the chronology.
        prices (PriceEvolutionPanel): The view of the prices of providers and services over time.
        markets (MarketsPanel): The market shares and stock values of the leaders, worldwide and by area, and their
            correlation.
        market_sections (List[ChartSection]): The cards of the markets: the shares, the stocks, their correlation.
        financials (CompanyFinancialsPanel): The latest figures of the companies drawn, with how each was computed and
            the document it was read from, and the explanation of the indicators drawn.
        drivers (DriversPanel): The "Rise drivers" analysis: its controls (pickers, run and export buttons, status).
        drivers_card (ResultsCard): The body of the rise drivers card: its controls over a tab per view (the overview
            with the warnings, the results table, the correlations, the predominance, the coefficients, the scatters
            and the stored provider metrics).
        drivers_section (ChartSection): The rise drivers card.
        compounding (CompoundingPanel): The "Service compounding" analysis: its controls (pickers, run, export and crawl
            buttons, status, caveats).
        compounding_card (ResultsCard): The body of the service compounding card: its controls over a tab per view
            (the overview, the coverage, the inputs, every model, the summary and the foundations catalogue).
        compounding_section (ChartSection): The service compounding card.
        niches (NichesPanel): The "Niche dynamics" analysis: its controls (run button, status).
        niches_card (ResultsCard): The body of the niche dynamics card: its controls over a tab per view (the overview,
            the coverage, the breadth, the overlap matrix, the pairs followed and the market summary).
        niches_section (ChartSection): The niche dynamics card.
        ecosystems (EcosystemsPanel): The "Ecosystem cooperation" analysis: its controls (run button, status).
        ecosystems_card (ResultsCard): The body of the ecosystem cooperation card: its controls over a tab per view
            (the overview, the marketplaces, the shared publishers, the multihoming degree, the pairs followed, the
            precedence and the encroachment).
        ecosystems_section (ChartSection): The ecosystem cooperation card.
        pricing (PricingPanel): The "Price history" analysis: its controls (run button, usage profile, status).
        pricing_card (ResultsCard): The body of the price history card: its controls over a tab per view (the
            overview, the indicators per provider and bloc, the compute index, the price changes, the reactions, the
            EU Data Act and the forecast back-test).
        pricing_section (ChartSection): The price history card.
        logger (Logger): The view logger.

    Notes:
        - One card ("Cloud Provider general trends") holds three views, one shown at a time (the view shown is
          remembered): the configurable chart, the leaders and the prices.
        - The chart draws the company financials too: the indicators of the companies (revenue, profit, margins,
          R&D, patents, health scores...) are y metrics, per company or per provider (its parent company), on up to
          four value axes. Under the chart, the latest figures of the companies drawn (every indicator of the
          families drawn, with its sources) and the explanation of each indicator.
        - The chart compares the datasets with each other: the market statistics, the catalogues and the
          marketplaces, per provider, per geopolitical bloc, or per delivery method, audience, domain or category of
          the stored items. Its y axis draws every metric ticked, one line per series and metric, on two value axes
          when they have two units.
        - The chart can be switched to any other analysis metric, kind or ready-made chart (those of the catalogues
          and marketplaces included), or back to the charts saved in the former tabs of the card (one per chart,
          before they were merged: `FormerCharts`).
        - The prices view draws the prices of providers and services over the stored history, and adds the
          equivalent services of the other providers from the correspondences (`PriceEvolution`).
        - The leaders of digital infrastructure (1964 to today) show who led each segment, with the notable events
          drawn as dashed markers, the policy-shock look of mega-trends (`docs/analysis/leaders-chronology.md`).
        - The market shares (StatCounter, Synergy) and the stock values (Google Finance) of the leaders follow, by
          area and currency, with their correlation (`docs/analysis/market-shares-and-stocks.md`). A click on a
          leader band opens them on its segment and company, and the events picked mark all three charts.
        - The rise drivers rank the criteria by their share of the variance of a target they explain
          (`docs/analysis/rise-drivers.md`).
        - The service compounding tests whether mastering some services helps a provider build the next ones, on AWS
          and on every dated public-cloud provider (`docs/analysis/service-capability-compounding.md`, results in
          `docs/analysis/service-capability-compounding-results.md`).
        - The niche dynamics measure how each provider's catalogue spreads over the domains and overlaps its rivals',
          year by year (`docs/analysis/market-models/10-niche-dynamics-cooperation.md`).
        - The ecosystem cooperation measures the partners rival marketplaces share and the platforms' launches into
          their partners' categories (same chapter, §10.7).
        - The price history measures the providers' price indicators today and their prices over the stored history,
          the archived past included (`docs/analysis/price-history.md`).
    """

    EVOLUTION_KEY: ClassVar[str] = "analysis/evolution"
    EVOLUTION_TITLE: ClassVar[str] = "Cloud Provider general trends"
    LEADERS_KEY: ClassVar[str] = "analysis/leaders"
    PRICES_KEY: ClassVar[str] = "analysis/prices"
    DRIVERS_KEY: ClassVar[str] = "analysis/drivers"
    DRIVERS_TITLE: ClassVar[str] = "Rise drivers"
    COMPOUNDING_KEY: ClassVar[str] = "analysis/compounding"
    COMPOUNDING_TITLE: ClassVar[str] = "Service compounding"
    NICHES_KEY: ClassVar[str] = "analysis/niches"
    NICHES_TITLE: ClassVar[str] = "Niche dynamics"
    ECOSYSTEMS_KEY: ClassVar[str] = "analysis/ecosystems"
    ECOSYSTEMS_TITLE: ClassVar[str] = "Ecosystem cooperation"
    PRICING_KEY: ClassVar[str] = "analysis/pricing"
    PRICING_TITLE: ClassVar[str] = "Price history"
    FIGURES_HEIGHT: ClassVar[int] = 200
    CHARTS: ClassVar[Tuple[Tuple[str, ChartScope, ChartPreset], ...]] = (
        ("analysis/trends", ChartScope.ANALYSIS, ChartPreset.PROVIDER_GROWTH),
    )

    def __init__(
        self,
        theme: Theme,
        loop: StorageLoop,
        store: Optional[ChartStateStore] = None,
        statistics_source: str = "synergy",
        logger: Optional[Logger] = None,
        catalogues: Optional[CatalogueSet] = None,
    ) -> None:
        """Build the view, reading nothing until `refresh`.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            store (Optional[ChartStateStore]): The store of the chart states, remembered for the session by default.
            statistics_source (str): The market statistics source compared with the providers.
            logger (Optional[Logger]): The view logger.
            catalogues (Optional[CatalogueSet]): The curated catalogues of the cards, those of the bundle by default.
        """
        super().__init__()
        self.theme = theme
        self.logger = logger if logger else getLogger(__name__)
        self.store = store if store else ChartStateStore()
        self.sections = SectionsToolbar(self.logger)
        self.panels: List[ChartPanel] = []
        self.controllers: List[StoredChartController] = []
        self.history = HistoryPanel(theme, catalogues.chronology if catalogues else None, logger=self.logger)
        self.financials = CompanyFinancialsPanel(
            theme,
            loop,
            chronology=self.history.chronology,
            markets=catalogues.markets if catalogues else None,
            companies=catalogues.companies if catalogues else None,
            logger=self.logger,
        )
        self.financials.figures_body.setMinimumHeight(self.FIGURES_HEIGHT)
        self.links = CompanyLinks(self.history.chronology, self.logger)
        self.evolution = EvolutionCard(self.EVOLUTION_KEY, self.store, self.logger)
        self.former = FormerCharts(theme, self.store, self.logger)
        self.trends = QSplitter(Qt.Orientation.Vertical)
        self.trends.setChildrenCollapsible(False)
        for key, scope, preset in self.CHARTS:
            panel = ChartPanel(
                theme,
                scope,
                key,
                self.store,
                preset,
                logger=self.logger,
                former=self.former.charts(),
                initial=self.former.merged(),
                companies=self.financials.choices,
            )
            self.trends.addWidget(panel)
            title, subtitle = panel.heading()
            self.evolution.add_view(key, title, self.trends, panel.tools, subtitle)
            panel.heading_changed.connect(partial(self.evolution.rename, key))
            panel.axes_changed.connect(self._on_trend_axes)
            panel.result_shown.connect(self._on_trend_result)
            self.panels.append(panel)
            self.controllers.append(StoredChartController(panel, loop, statistics_source))
        self.trends.addWidget(self.financials.figures_body)
        self.trends.setStretchFactor(0, 3)
        self.trends.setStretchFactor(1, 2)
        self.financials.figures_body.setVisible(self._company_metrics(self.panels[0].axes()) != [])
        self.leaders = QSplitter(Qt.Orientation.Vertical)
        self.leaders.setChildrenCollapsible(False)
        self.leaders.addWidget(self.history.chart)
        self.leaders.addWidget(self.history.table)
        self.leaders.setStretchFactor(0, 3)
        self.leaders.setStretchFactor(1, 1)
        self.evolution.add_view(
            self.LEADERS_KEY,
            "Leaders",
            self.leaders,
            self.history.selector,
            "Who led each segment of computing since 1964, a band per leader, over the chronology of every change of "
            "leader and notable event. Dashed red lines are notable events (regulation, deals, bankruptcies, "
            "listings, launches): hover them, pick them in the menu, click to find them in the chronology.",
        )
        self.prices = PriceEvolutionPanel(theme, loop, logger=self.logger)
        self.evolution.add_view(
            self.PRICES_KEY,
            "Prices",
            self.prices,
            self.prices.controls,
            "The prices of providers and services over time, the archived past included: the monthly median in US "
            "dollars per unit, or the prices of one service one by one, with the equivalent services of the other "
            "providers from the correspondences.",
        )
        self.evolution_section = self.sections.add(
            ChartSection(
                self.EVOLUTION_KEY,
                self.EVOLUTION_TITLE,
                self.evolution,
                self.store,
                self.evolution.tools,
                logger=self.logger,
            )
        )
        self.evolution.subtitle_changed.connect(self._on_evolution_subtitle)
        self.evolution.restore()
        self.markets = MarketsPanel(
            theme,
            loop,
            catalog=catalogues.markets if catalogues else None,
            chronology=self.history.chronology,
            logger=self.logger,
        )
        self.market_sections: List[ChartSection] = []
        for market_card, market_title, market_subtitle, market_body in (
            (
                "analysis/markets/shares",
                "Market shares",
                "The share of each company over time in a segment, worldwide, by continent, in the EU-27 (estimated) "
                "or in a country, by device. Usage shares (StatCounter) are page views, not users or revenue.",
                self.markets.share_body,
            ),
            (
                "analysis/markets/stocks",
                "Stock values",
                "The value of the listings of the leaders over time, in their currency or converted, indexed or "
                "not, every listing or an index per region of headquarters, and the valuation points of the "
                "companies without a price history.",
                self.markets.stock_body,
            ),
            (
                "analysis/markets/correlation",
                "Share vs stock",
                "Does a company's stock follow its market share, or the other way round? Rank correlation of the "
                "monthly changes lag by lag, with block-bootstrap intervals, and Granger tests both ways.",
                self.markets.correlation_body,
            ),
        ):
            market_section = self.sections.add(
                ChartSection(market_card, market_title, market_body, self.store, logger=self.logger)
            )
            market_section.set_heading(market_title, market_subtitle)
            self.market_sections.append(market_section)
        self.history.selector.changed.connect(self._on_events)
        self.history.chart.picked.connect(self._on_leader)
        self._on_events(self.history.selector.selected())
        self.drivers = DriversPanel(theme, loop, logger=self.logger)
        self.drivers_card = ResultsCard(self.DRIVERS_KEY, self.store, self.drivers, self.logger)
        self.drivers_card.add_views(self.drivers.result_views())
        self.drivers.overview.view_requested.connect(self.drivers_card.select)
        self.drivers.comparison.view_requested.connect(self.drivers_card.select)
        self.drivers.evolution.view_requested.connect(self.drivers_card.select)
        self.drivers_section = self._results_section(self.DRIVERS_KEY, self.DRIVERS_TITLE, self.drivers_card)
        self.compounding = CompoundingPanel(theme, loop, chronology=self.history.chronology, logger=self.logger)
        self.compounding_card = ResultsCard(self.COMPOUNDING_KEY, self.store, self.compounding, self.logger)
        self.compounding_card.add_views(self.compounding.result_views())
        self.compounding.overview.view_requested.connect(self.compounding_card.select)
        self.compounding_section = self._results_section(
            self.COMPOUNDING_KEY, self.COMPOUNDING_TITLE, self.compounding_card
        )
        self.niches = NichesPanel(theme, loop, logger=self.logger)
        self.niches_card = ResultsCard(self.NICHES_KEY, self.store, self.niches, self.logger)
        self.niches_card.add_views(self.niches.result_views())
        self.niches.overview.view_requested.connect(self.niches_card.select)
        self.niches_section = self._results_section(self.NICHES_KEY, self.NICHES_TITLE, self.niches_card)
        self.ecosystems = EcosystemsPanel(theme, loop, logger=self.logger)
        self.ecosystems_card = ResultsCard(self.ECOSYSTEMS_KEY, self.store, self.ecosystems, self.logger)
        self.ecosystems_card.add_views(self.ecosystems.result_views())
        self.ecosystems.overview.view_requested.connect(self.ecosystems_card.select)
        self.ecosystems_section = self._results_section(
            self.ECOSYSTEMS_KEY, self.ECOSYSTEMS_TITLE, self.ecosystems_card
        )
        self.pricing = PricingPanel(theme, loop, logger=self.logger)
        self.pricing_card = ResultsCard(self.PRICING_KEY, self.store, self.pricing, self.logger)
        self.pricing_card.add_views(self.pricing.result_views())
        self.pricing.overview.view_requested.connect(self.pricing_card.select)
        self.pricing_section = self._results_section(self.PRICING_KEY, self.PRICING_TITLE, self.pricing_card)
        heading = QLabel("Competitive & geopolitical analysis")
        heading.setObjectName("title")
        caption = QLabel(
            "The market statistics, catalogues and "
            "marketplaces compared per provider and per bloc "
            "(United States, European Union, China, Russia), "
            "and the software type and audience mix of each provider "
            "(developer tools, end-user software, or both), the leaders of digital infrastructure since 1964 with "
            "their chronology, the prices of the providers and services over time, the drivers of the rise of the "
            "providers, and whether mastering some cloud services helps a provider build the next ones."
        )
        caption.setObjectName("muted")
        caption.setWordWrap(True)
        header = QHBoxLayout()
        header.addWidget(heading)
        header.addStretch(1)
        header.addWidget(self.sections)
        heading_row = QWidget()
        heading_row.setLayout(header)
        column = SectionStack(scrollable=True, logger=self.logger)
        column.add_widget(heading_row)
        column.add_widget(caption)
        column.add_section(self.evolution_section, 1)
        for index, section in enumerate(self.market_sections):
            column.add_section(section, 1 if index < 2 else 0)
        column.add_section(self.drivers_section, 1)
        column.add_section(self.compounding_section, 1)
        column.add_section(self.niches_section, 1)
        column.add_section(self.ecosystems_section, 1)
        column.add_section(self.pricing_section, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(column, 1)
        layout.addStretch(0)
        self.logger.debug("Analysis view built with %d charts.", len(self.panels))

    ############################
    # Internal Helpers Methods #
    ############################

    def _company_metrics(self, axes: ChartAxes) -> List[CompanyIndicator]:
        """Get the company indicators a chart draws.

        Args:
            axes (ChartAxes): The chart axes.

        Returns:
            List[CompanyIndicator]: The indicators of its company metrics on either axis, none for a chart without one.
        """
        return [metric.indicator for metric in (axes.x, axes.y, *axes.extra_y) if metric.indicator is not None]

    def _on_trend_axes(self, axes: ChartAxes) -> None:
        """Show the company figures under the chart while it draws a company metric (filled once it is drawn).

        Args:
            axes (ChartAxes): The chart axes.
        """
        indicators = self._company_metrics(axes)
        self.financials.figures_body.setVisible(bool(indicators))
        if not indicators:
            self.logger.debug("No company metric drawn: the company figures are hidden.")

    def _on_trend_result(self, axes: ChartAxes, result: TrendResult) -> None:
        """Print the latest figures of the companies drawn, for the families of the company metrics drawn.

        Args:
            axes (ChartAxes): The axes of the series drawn.
            result (TrendResult): The series drawn (the companies are those of their lines).
        """
        indicators = self._company_metrics(axes)
        if not indicators:
            return
        keys = dict.fromkeys(one.key for one in result.series if one.key)
        if axes.series_by is SeriesGrouping.COMPANY:
            companies = list(keys)
        else:
            companies = [company for key in keys if (company := self.links.company_of(key)) is not None]
        companies = list(dict.fromkeys(companies)) or self.links.companies(axes)
        self.logger.info("Company figures of %d companies for %d indicators.", len(companies), len(indicators))
        self.financials.show_figures(companies, indicators)

    def _on_events(self, keys: List[str]) -> None:
        """Mark the events picked in the leaders card on the market charts too.

        Args:
            keys (List[str]): Their keys.
        """
        chronology = self.history.chronology
        wanted = set(keys)
        if not chronology:
            self.logger.warning("No chronology loaded: the %d events picked are not marked on the markets.", len(keys))
        events = [event for event in chronology.events if event.key in wanted] if chronology else []
        self.logger.debug("Marking %d of the %d picked events on the market and price charts.", len(events), len(keys))
        self.markets.set_events(events)
        self.prices.set_events(events, chronology)

    def _on_card_subtitle(self, section: ChartSection, title: str, subtitle: str) -> None:
        """Show under the title of an analysis card what its view shown shows.

        Args:
            section (ChartSection): The card.
            title (str): Its title.
            subtitle (str): What the view shows.
        """
        section.set_heading(title, subtitle)

    def _results_section(self, key: str, title: str, card: ResultsCard) -> ChartSection:
        """Build the card of an analysis: its controls over a tab per view of its results.

        Args:
            key (str): The card key.
            title (str): The card title.
            card (ResultsCard): The body: the controls and the views.

        Returns:
            ChartSection: The card, its header showing the tools of the view shown, the view shown last restored.
        """
        section = self.sections.add(ChartSection(key, title, card, self.store, card.tools(), logger=self.logger))
        card.subtitle_changed.connect(partial(self._on_card_subtitle, section, title))
        card.restore()
        section.set_heading(title, card.subtitle())
        self.logger.debug("Analysis card %s built with %d views.", key, len(card.view_keys()))
        return section

    def _on_evolution_subtitle(self, subtitle: str) -> None:
        """Show under the title of the merged card what its view shown draws.

        Args:
            subtitle (str): What the view draws.
        """
        self.evolution_section.set_heading(self.EVOLUTION_TITLE, subtitle)

    def _on_leader(self, key: str) -> None:
        """Open the market cards on the segment and company of a leader band clicked.

        Args:
            key (str): The key of the band or marker clicked (`reign:...` or `event:...`).
        """
        self.logger.debug("Leader band %s clicked.", key)
        if key.startswith("reign:") and self.markets.focus_reign(key):
            for section in self.market_sections[:2]:
                section.set_expanded(True)
            self.logger.info("Market cards opened on the leader %s.", key)
        else:
            self.logger.debug("The click on %s opens no market card.", key)

    ############################
    # Publicly Exposed Methods #
    ############################

    def follow(self, catalog: ProfileCatalog) -> None:
        """Offer the stored usage profiles to the price cards, following their changes (Usage profiles menu).

        Args:
            catalog (ProfileCatalog): The stored profiles, shared by the window.
        """
        catalog.changed.connect(lambda: self.prices.set_profiles(catalog.profiles))
        catalog.changed.connect(lambda: self.pricing.set_profiles(catalog.profiles))
        self.prices.set_profiles(catalog.profiles)
        self.pricing.set_profiles(catalog.profiles)
        self.logger.debug("Analysis view following the usage profile catalog.")

    def refresh(self) -> None:
        """Read every chart again (a dataset was written)."""
        self.prices.clear_results()
        self.logger.debug("Refreshing the %d analysis charts.", len(self.controllers))
        for controller in self.controllers:
            controller.refresh()
        self.markets.refresh()
        self.drivers.refresh()
        self.compounding.refresh()
        self.niches.refresh()
        self.ecosystems.refresh()
        self.pricing.refresh()
        self.logger.info(
            "Analysis view refreshed: %d charts, the markets, the company financials, the rise drivers, the "
            "service compounding, the niche dynamics, the ecosystem cooperation and the price history.",
            len(self.controllers),
        )

    def set_available(self, available: FrozenSet[DatasetKind]) -> None:
        """Tell which datasets are stored, for the options and the empty states of the charts.

        Args:
            available (FrozenSet[DatasetKind]): The stored datasets.
        """
        self.logger.debug("Available datasets for the analysis charts: %s.", sorted(kind.value for kind in available))
        if not available:
            self.logger.warning("No dataset stored: the analysis charts show their empty state.")
        for panel in self.panels:
            panel.set_available(available)
