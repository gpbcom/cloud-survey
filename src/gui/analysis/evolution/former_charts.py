from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# First Party Imports.
from analytics.series.axis_rules import AxisRules
from analytics.series.chart_presets import ChartPresets
from gui.charts.common.chart_labels import ChartLabels
from gui.charts.panels.styling.chart_titles import ChartTitles
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.theme import Theme
from models.trends.chart_axes import ChartAxes
from models.trends.enums import ChartKind


class FormerCharts:
    """The charts saved in the former tabs of the "Cloud Provider general trends" card, now one chart.

    Attributes:
        KEYS (ClassVar[Tuple[str, ...]]): The keys of the former charts, in their former tab order.
        store (ChartStateStore): The store of the chart states, holding the saved axes of the former charts.
        presets (ChartPresets): The ready-made charts, translating the marketplace charts to the analysis scope.
        rules (AxisRules): The chart rules.
        titles (ChartTitles): The writer of the chart titles.
        logger (Logger): The former charts logger.

    Notes:
        - The card had one tab per configurable chart: four analysis charts and two marketplace charts. Their saved
          axes stay in the store: the merged chart offers each of them as it was saved (`charts`), the marketplace
          ones translated to the analysis scope.
        - The merged chart first draws the y metrics of every former line chart together (`merged`), as long as the
          rules allow it (two units at most, the same grouping and x axis as the first one).
    """

    KEYS: ClassVar[Tuple[str, ...]] = (
        "analysis/positioning",
        "analysis/rank",
        "analysis/blocs",
        "analysis/publishers",
        "analysis/domain-trends",
        "analysis/audience",
    )

    def __init__(self, theme: Theme, store: ChartStateStore, logger: Optional[Logger] = None) -> None:
        """Initialize the former charts, reading nothing yet.

        Args:
            theme (Theme): The application theme, for the chart titles.
            store (ChartStateStore): The store of the chart states.
            logger (Optional[Logger]): The former charts logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.store = store
        self.presets = ChartPresets()
        self.rules = AxisRules()
        self.titles = ChartTitles(ChartLabels(theme))

    ############################
    # Internal Helpers Methods #
    ############################

    def _saved(self) -> List[ChartAxes]:
        """Read the saved axes of the former charts, in the analysis scope.

        Returns:
            List[ChartAxes]: The axes of each former chart saved and drawable in the analysis scope, once each, in
                the former tab order.
        """
        saved: List[ChartAxes] = []
        for key in self.KEYS:
            axes = self.store.axes(key)
            if axes is None:
                self.logger.debug("No saved axes for the former chart %s.", key)
                continue
            translated = self.presets.in_analysis(axes)
            if translated is None:
                self.logger.warning("The former chart %s cannot be drawn in the analysis scope: it is left out.", key)
                continue
            repaired = self.rules.repair(translated)
            if repaired not in saved:
                saved.append(repaired)
        self.logger.debug("%d former charts read from the store.", len(saved))
        return saved

    ############################
    # Publicly Exposed Methods #
    ############################

    def charts(self) -> List[Tuple[str, ChartAxes]]:
        """Get the former charts, as they were saved.

        Returns:
            List[Tuple[str, ChartAxes]]: The title and analysis axes of each former chart, in the former tab order.
        """
        charts = [(self.titles.title(axes), axes) for axes in self._saved()]
        self.logger.info("%d former charts offered.", len(charts))
        return charts

    def merged(self) -> Optional[ChartAxes]:
        """Get the axes drawing the y metrics of every former line chart together.

        Returns:
            Optional[ChartAxes]: The first former line chart, drawing the y metrics of the other former line charts
                too (those the rules allow), `None` without former line chart.
        """
        lines = [axes for axes in self._saved() if axes.chart is ChartKind.LINE]
        if not lines:
            self.logger.debug("No former line chart: the merged chart shows its default.")
            return None
        first = lines[0]
        extras = [metric for axes in lines[1:] for metric in self.rules.drawn(axes)]
        merged = self.rules.repair(first.model_copy(update={"extra_y": (*first.extra_y, *extras), "preset": None}))
        self.logger.info(
            "Merged chart drawing %s from %d former line charts.",
            ", ".join(metric.value for metric in self.rules.drawn(merged)),
            len(lines),
        )
        return merged
