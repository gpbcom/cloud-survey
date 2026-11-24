from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from operator import attrgetter
from typing import ClassVar, Dict, List, Optional, Tuple, cast

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

# First Party Imports.
from analytics.pipeline.chart_assembler import ChartAssembler
from analytics.pipeline.statistics_series import StatisticsSeries
from gui.charts.panels.chart_panel import ChartPanel
from gui.charts.plots.series.metric_line_chart import MetricLineChart
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.charts.sections.section.chart_section import ChartSection
from gui.charts.sections.section.sections_toolbar import SectionsToolbar
from gui.layout.panes.section_stack import SectionStack
from gui.statistics.charts.market_size_chart import MarketSizeChart, SizeBar
from gui.statistics.charts.share.share_bar import ShareBar
from gui.statistics.charts.share.share_bar_chart import ShareBarChart, ShareGroup
from gui.statistics.view.perimeter_panel import PerimeterPanel
from gui.theme import Theme
from gui.widgets.compact_combo import CompactCombo
from models.cloud.enums import MarketPlayer, MarketRegion, MarketSegment
from models.stats.market_report import MarketReport
from models.stats.market_statistics import MarketStatistics
from models.storage.enums import DatasetKind
from models.trends.enums import ChartKind, ChartScope

GroupKey = Tuple[MarketRegion, MarketSegment]


class StatisticsView(QWidget):
    """Cloud market statistics: market shares of the latest selected period, their trend and the market size.

    Attributes:
        REGION_TAGS (ClassVar[Dict[MarketRegion, str]]): The short tag of each region, in the size chart.
        refresh_requested (pyqtSignal): Emitted when the statistics should be crawled again.
        theme (Theme): The application theme.
        store (ChartStateStore): The store of the chart states.
        statistics (Optional[MarketStatistics]): The shown statistics, `None` before the first crawl.
        panel (PerimeterPanel): The perimeter checkboxes.
        source_label (QLabel): The source of the figures, linking to the article.
        share_chart (ShareBarChart): The market shares of the latest selected period.
        trend_panel (ChartPanel): The configurable chart of the selected reports (the market share trend first).
        trend_chart (MetricLineChart): The line chart of the trend panel.
        size_chart (MarketSizeChart): The market size of the selected periods.
        sections (SectionsToolbar): Expands or collapses every chart of the view.
        share_section (ChartSection): The collapsible card of the market shares.
        trend_section (ChartSection): The collapsible card of the configurable chart.
        size_section (ChartSection): The collapsible card of the market size.
        series (StatisticsSeries): The builder of the chart series of the statistics.
        assembler (ChartAssembler): The assembler of the drawn series.
        mentions_label (QLabel): The providers named without a market share.
        empty_label (QLabel): Shown when there are no statistics.
        refresh_button (QPushButton): Requests a new crawl of the statistics.
        source_box (CompactCombo): The source of statistics shown: two firms are never mixed in a chart.
        MAIN_SOURCE (ClassVar[str]): The source shown at first.

    Notes:
        - The perimeter (regions, segments, providers and periods) is chosen with checkboxes. The share of the
          others is computed as 100% minus the published shares, and the providers named without a share are listed.
        - The configurable chart shows any statistics metric over the periods or over another metric, per player or
          per bloc, with forecasts, ranks and shares of the total.
    """

    REGION_TAGS: ClassVar[Dict[MarketRegion, str]] = {
        MarketRegion.WORLDWIDE: "WW",
        MarketRegion.EUROPE: "EU",
        MarketRegion.CHINA: "CN",
        MarketRegion.RUSSIA: "RU",
        MarketRegion.FRANCE: "FR",
        MarketRegion.GERMANY: "DE",
        MarketRegion.ITALY: "IT",
        MarketRegion.SPAIN: "ES",
        MarketRegion.BELGIUM: "BE",
        MarketRegion.SWITZERLAND: "CH",
        MarketRegion.LUXEMBOURG: "LU",
        MarketRegion.NETHERLANDS: "NL",
        MarketRegion.UNITED_KINGDOM: "GB",
    }

    MAIN_SOURCE: ClassVar[str] = "synergy"

    refresh_requested = pyqtSignal()
    source_changed = pyqtSignal(str)

    def __init__(self, theme: Theme, logger: Optional[Logger] = None, store: Optional[ChartStateStore] = None) -> None:
        """Build the view, without statistics.

        Args:
            theme (Theme): The application theme.
            logger (Optional[Logger]): The view logger.
            store (Optional[ChartStateStore]): The store of the chart states, remembered for the session by default.
        """
        super().__init__()
        self.theme = theme
        self.logger = logger if logger else getLogger(__name__)
        self.store = store if store else ChartStateStore(logger=self.logger)
        self.series = StatisticsSeries(self.logger)
        self.assembler = ChartAssembler(self.logger)
        self.statistics: Optional[MarketStatistics] = None
        self.panel = PerimeterPanel(theme)
        self.source_label = QLabel()
        self.source_label.setObjectName("muted")
        self.source_label.setTextFormat(Qt.TextFormat.RichText)
        self.source_label.setOpenExternalLinks(True)
        self.source_label.setWordWrap(True)
        self.share_chart = ShareBarChart(theme)
        self.trend_panel = ChartPanel(theme, ChartScope.STATISTICS, "statistics/trends", self.store, None, self.logger)
        self.trend_chart = cast(MetricLineChart, self.trend_panel.charts[ChartKind.LINE])
        self.size_chart = MarketSizeChart(theme)
        self.sections = SectionsToolbar(self.logger)
        latest = "Market shares of the latest selected period"
        self.share_section = self.sections.add(ChartSection("statistics/shares", latest, self.share_chart, self.store))
        self.trend_section = self.sections.add(
            ChartSection(
                "statistics/trends", self.trend_panel.heading()[0], self.trend_panel, self.store, self.trend_panel.tools
            )
        )
        size = ChartSection("statistics/size", "Market size", self.size_chart, self.store)
        self.size_section = self.sections.add(size)
        self.trend_section.set_heading(*self.trend_panel.heading())
        self.trend_panel.heading_changed.connect(self.trend_section.set_heading)
        self.mentions_label = QLabel()
        self.mentions_label.setWordWrap(True)
        self.empty_label = QLabel("No market statistics of this source yet: refresh the statistics.")
        self.empty_label.setObjectName("muted")
        self.refresh_button = QPushButton("\u27f3  Refresh the statistics")
        self.source_box = CompactCombo(logger=self.logger)
        for source, label in theme.STATISTICS_SOURCES.items():
            self.source_box.addItem(label, source)
        self.source_box.currentIndexChanged.connect(self._on_source_changed)
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        self._build_layout()
        self.panel.perimeter_changed.connect(self._update_charts)
        self.trend_panel.axes_changed.connect(lambda axes: self._update_trend())
        self.set_statistics(None)

    ############################
    # Internal Helpers Methods #
    ############################

    def _build_layout(self) -> None:
        """Lay the perimeter panel out on the left and the charts on the right, sharing a scrollable column."""
        header = QHBoxLayout()
        title = QLabel("Cloud market shares")
        title.setObjectName("title")
        header.addWidget(title)
        header.addWidget(self.source_box)
        header.addStretch(1)
        header.addWidget(self.sections)
        header.addWidget(self.refresh_button)
        heading = QWidget()
        heading.setLayout(header)
        charts = SectionStack(scrollable=True, logger=self.logger)
        for widget in (heading, self.source_label, self.empty_label):
            charts.add_widget(widget)
        charts.add_section(self.share_section, 0)
        charts.add_section(self.trend_section, 2)
        charts.add_section(self.size_section, 1)
        charts.add_widget(self.mentions_label)
        column = QVBoxLayout()
        column.addWidget(charts, 1)
        column.addStretch(0)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(self.panel)
        layout.addLayout(column, 1)

    def _chosen_source(self) -> str:
        """Get the chosen source of statistics.

        Returns:
            str: The name of its stored dataset.
        """
        return str(self.source_box.currentData())

    def _on_source_changed(self) -> None:
        """Ask for the statistics of the chosen source, with a new perimeter."""
        source = self._chosen_source()
        self.logger.info("Statistics source changed to %s.", source)
        self.panel.reset(whole=source != self.MAIN_SOURCE)
        self.source_changed.emit(source)

    def _selected_reports(self) -> List[MarketReport]:
        """Get the reports within the checked regions, segments and periods.

        Returns:
            List[MarketReport]: The reports, in chronological order.
        """
        if self.statistics is None:
            return []
        regions, segments, periods = self.panel.regions(), self.panel.segments(), self.panel.periods()
        reports = [
            report
            for report in self.statistics.reports
            if report.region in regions and report.segment in segments and report.period in periods
        ]
        return sorted(reports, key=lambda report: report.sort_key())

    def _groups(self, reports: List[MarketReport]) -> Dict[GroupKey, List[MarketReport]]:
        """Group reports by region and segment.

        Args:
            reports (List[MarketReport]): The reports, in chronological order.

        Returns:
            Dict[GroupKey, List[MarketReport]]: The reports of each region and segment, in region then segment order,
                each in chronological order.
        """
        groups: Dict[GroupKey, List[MarketReport]] = {}
        for report in reports:
            groups.setdefault((report.region, report.segment), []).append(report)
        regions, segments = list(MarketRegion), list(MarketSegment)
        order = sorted(groups, key=lambda key: (regions.index(key[0]), segments.index(key[1])))
        return {key: groups[key] for key in order}

    def _bar(self, report: MarketReport, player: MarketPlayer) -> Optional[ShareBar]:
        """Build the bar of a player in a report.

        Args:
            report (MarketReport): The report.
            player (MarketPlayer): The player.

        Returns:
            Optional[ShareBar]: The bar, `None` when the report gives no share of the player.
        """
        share = report.share_of(player)
        if share is None:
            return None
        published_others = player is MarketPlayer.OTHERS and not share.computed
        return ShareBar(
            label=self.theme.PUBLISHED_OTHERS_LABEL if published_others else self.theme.player_label(player),
            share_pct=share.share_pct,
            color=self.theme.player_color(player),
            low_pct=share.share_low_pct,
            high_pct=share.share_high_pct,
            approximate=share.approximate,
            computed=share.computed,
        )

    def _share_groups(self, groups: Dict[GroupKey, List[MarketReport]]) -> List[ShareGroup]:
        """Build the bar groups of the latest report of each region and segment.

        Args:
            groups (Dict[GroupKey, List[MarketReport]]): The reports of each region and segment.

        Returns:
            List[ShareGroup]: The title and the bars of each group having a share of a checked player.
        """
        bar_groups: List[ShareGroup] = []
        for (region, segment), reports in groups.items():
            latest = reports[-1]
            bars = [bar for player in self.panel.players() if (bar := self._bar(latest, player)) is not None]
            if bars:
                title = f"{self.theme.REGION_LABELS[region]} · {self.theme.SEGMENT_LABELS[segment]}"
                bar_groups.append((f"{title} · {latest.period}", bars))
        return bar_groups

    def _update_trend(self) -> None:
        """Show the configurable chart of the checked perimeter."""
        axes = self.trend_panel.axes()
        raw = self.series.build(self._selected_reports(), self.panel.players(), axes)
        self.trend_panel.show_result(axes, self.assembler.assemble(axes, raw))

    def _sizes(self, reports: List[MarketReport]) -> List[SizeBar]:
        """Build the market size bars of the reports giving a market size.

        Args:
            reports (List[MarketReport]): The reports, in chronological order.

        Returns:
            List[SizeBar]: The label, size, currency and growth of each bar.
        """
        regions = {report.region for report in reports}
        bars: List[SizeBar] = []
        for report in reports:
            if report.market_size_bn is None:
                continue
            label = report.period if len(regions) == 1 else f"{report.period} {self.REGION_TAGS[report.region]}"
            bars.append((label, report.market_size_bn, report.currency, report.growth_pct))
        return bars

    def _mentions(self, groups: Dict[GroupKey, List[MarketReport]]) -> str:
        """Describe the providers named without a share in the latest report of each group.

        Args:
            groups (Dict[GroupKey, List[MarketReport]]): The reports of each region and segment.

        Returns:
            str: The providers, ranked first, or an empty text when none is named.
        """
        names: Dict[str, Optional[int]] = {}
        for reports in groups.values():
            for mention in reports[-1].mentions:
                if names.get(mention.name) is None:
                    names[mention.name] = mention.rank
        if not names:
            return ""
        ordered = sorted(names.items(), key=lambda item: (item[1] is None, item[1] or 0, item[0]))
        listed = ", ".join(f"{rank}. {name}" if rank else name for name, rank in ordered)
        return f"Not quantified by {self.statistics.source if self.statistics else 'the source'}: {listed}."

    def _revenues(self, groups: Dict[GroupKey, List[MarketReport]]) -> str:
        """Describe the revenues of the latest report of each group, for a source publishing no share.

        Args:
            groups (Dict[GroupKey, List[MarketReport]]): The reports of each region and segment.

        Returns:
            str: The revenues, empty when no report gives one.
        """
        lines: List[str] = []
        for reports in groups.values():
            with_revenues = [report for report in reports if report.revenues]
            if not with_revenues:
                continue
            latest = with_revenues[-1]
            amounts = sorted(latest.revenues, key=attrgetter("amount_bn"), reverse=True)
            listed = ", ".join(f"{self.theme.player_label(one.player)} {one.amount_bn:.2f}" for one in amounts)
            lines.append(f"Revenue in {latest.period} ({latest.currency} bn): {listed}.")
        self.logger.debug("%d lines of revenues.", len(lines))
        return "\n".join(lines)

    def _source(self, reports: List[MarketReport]) -> str:
        """Describe the source of the latest selected report, linking to its article.

        Args:
            reports (List[MarketReport]): The reports, in chronological order.

        Returns:
            str: The rich text source line, empty when no report is selected.
        """
        if not reports or self.statistics is None:
            return ""
        latest = max(reports, key=lambda report: (report.published, report.sort_key()))
        link = f'<a href="{html.escape(latest.source_url, quote=True)}">{html.escape(latest.title)}</a>'
        crawled = self.statistics.crawled_at.astimezone().strftime("%d %b %Y")
        source = html.escape(self.statistics.source)
        return f"Source: {source}, {link} ({latest.published:%d %b %Y}). Crawled on {crawled}."

    def _update_charts(self) -> None:
        """Show the charts of the checked perimeter."""
        reports = self._selected_reports()
        groups = self._groups(reports)
        self.share_chart.set_groups(self._share_groups(groups))
        self._update_trend()
        self.size_chart.set_bars(self._sizes(reports))
        lines = (self._revenues(groups), self._mentions(groups))
        self.mentions_label.setText("\n".join(line for line in lines if line))
        self.source_label.setText(self._source(reports))
        self.logger.debug("Statistics charts updated: %d reports in the perimeter.", len(reports))

    ############################
    # Publicly Exposed Methods #
    ############################

    def source(self) -> str:
        """Get the chosen source of statistics.

        Returns:
            str: The name of its stored dataset.
        """
        self.logger.debug("Chosen statistics source read.")
        return self._chosen_source()

    def set_statistics(self, statistics: Optional[MarketStatistics]) -> None:
        """Show statistics, keeping the perimeter choices.

        Args:
            statistics (Optional[MarketStatistics]): The statistics, `None` when never crawled.
        """
        self.statistics = statistics
        stored = statistics is not None and bool(statistics.reports)
        self.empty_label.setVisible(not stored)
        self.trend_panel.set_available(frozenset({DatasetKind.STATISTICS}) if stored else frozenset())
        self.panel.set_reports(statistics.reports if statistics else [])
