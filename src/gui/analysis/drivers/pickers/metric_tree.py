from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont
from PyQt6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem

# First Party Imports.
from gui.analysis.drivers.notes.criterion_tooltip import CriterionTooltip
from gui.theme import Theme
from models.drivers.enums import DriverRole, MetricFamily, ProviderMetric
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.metrics.metric_definition import MetricDefinition


class MetricTree(QTreeWidget):
    """The metrics a picker offers, grouped by family, each with a checkbox and what is stored of it.

    Attributes:
        METRIC_ROLE (ClassVar[int]): The item data role holding the metric value (empty on a family).
        TARGET_BADGE (ClassVar[str]): The mark of a metric which can also be a target.
        FEW_BADGE (ClassVar[str]): The mark of a target too few providers measure to be regressed.
        MIN_PROVIDERS (ClassVar[int]): The providers a target needs for a regression on the latest quarter (one
            criterion and three degrees of freedom).
        picks_changed (pyqtSignal): Emitted when a checkbox changes.
        focused (pyqtSignal): Emitted with the value of the metric focused or hovered.
        theme (Theme): The application theme.
        catalog (MetricCatalog): The definitions of the metrics.
        tooltips (CriterionTooltip): Writes the tooltip of each metric, and holds the stored coverage.
        role (DriverRole): The role the metrics are picked for.
        items (Dict[ProviderMetric, QTreeWidgetItem]): The item of each metric.
        logger (Logger): The tree logger.

    Notes:
        A family's checkbox checks or clears its whole family and shows a partial state. A metric without stored
        measures stays pickable (the next run computes the trend chart metrics) but is drawn muted.
    """

    METRIC_ROLE: ClassVar[int] = Qt.ItemDataRole.UserRole + 1
    TARGET_BADGE: ClassVar[str] = "◎"
    FEW_BADGE: ClassVar[str] = "⚠"
    MIN_PROVIDERS: ClassVar[int] = 4

    picks_changed = pyqtSignal()
    focused = pyqtSignal(str)

    def __init__(
        self,
        theme: Theme,
        catalog: MetricCatalog,
        tooltips: CriterionTooltip,
        role: DriverRole,
        definitions: Sequence[MetricDefinition],
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the tree of the metrics offered.

        Args:
            theme (Theme): The application theme.
            catalog (MetricCatalog): The definitions of the metrics.
            tooltips (CriterionTooltip): The tooltip writer.
            role (DriverRole): The role the metrics are picked for.
            definitions (Sequence[MetricDefinition]): The metrics offered, in catalogue order.
            logger (Optional[Logger]): The tree logger.
        """
        super().__init__()
        self.theme, self.catalog, self.tooltips, self.role = theme, catalog, tooltips, role
        self.logger = logger if logger else getLogger(__name__)
        self.items: Dict[ProviderMetric, QTreeWidgetItem] = {}
        self.setObjectName("metricTree")
        self.setColumnCount(2)
        self.setHeaderLabels(["Metric", "Stored"])
        header = self.header()
        if header is not None:
            header.setStretchLastSection(False)
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformRowHeights(True)
        self.setMouseTracking(True)
        self.setAlternatingRowColors(False)
        self._fill(definitions)
        if not self.items:
            self.logger.warning("The %s picker offers no metric.", role.value)
        self.itemChanged.connect(self._on_changed)
        self.currentItemChanged.connect(self._on_current)
        self.itemEntered.connect(self._on_entered)

    ############################
    # Internal Helpers Methods #
    ############################

    def _stored(self, metric: ProviderMetric) -> str:
        """Write what is stored of a metric, in short.

        Args:
            metric (ProviderMetric): The metric.

        Returns:
            str: e.g. `14 prov. · 2008Q4 to 2026Q3`, `not stored yet` without measures.
        """
        stored = self.tooltips.coverage.get(metric)
        if stored is None:
            return "not stored yet"
        few = f"{self.FEW_BADGE} " if self.role is DriverRole.TARGET and stored.providers < self.MIN_PROVIDERS else ""
        return f"{few}{stored.providers} prov. · {stored.first} to {stored.last}"

    def _fill(self, definitions: Sequence[MetricDefinition]) -> None:
        """List the metrics under their family.

        Args:
            definitions (Sequence[MetricDefinition]): The metrics offered.
        """
        muted = QBrush(QColor(self.theme.TEXT_MUTED))
        bold = QFont()
        bold.setBold(True)
        offered = {definition.metric for definition in definitions}
        for family in MetricFamily:
            members = [definition for definition in self.catalog.of_family(family) if definition.metric in offered]
            if not members:
                continue
            parent = QTreeWidgetItem([f"{self.tooltips.family(family)}  ({len(members)})", ""])
            parent.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsAutoTristate
            )
            parent.setCheckState(0, Qt.CheckState.Unchecked)
            parent.setFont(0, bold)
            explained = self.tooltips.help.family(family)
            if explained is not None:
                parent.setToolTip(0, explained.text)
            parent.setData(0, self.METRIC_ROLE, "")
            self.addTopLevelItem(parent)
            for definition in members:
                badge = f"  {self.TARGET_BADGE}" if definition.target and self.role is not DriverRole.TARGET else ""
                item = QTreeWidgetItem([definition.label + badge, self._stored(definition.metric)])
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
                )
                item.setCheckState(0, Qt.CheckState.Unchecked)
                item.setData(0, self.METRIC_ROLE, definition.metric.value)
                item.setToolTip(0, self.tooltips.metric(definition.metric, self.role))
                item.setForeground(1, muted)
                stored = self.tooltips.coverage.get(definition.metric)
                if stored is None:
                    item.setForeground(0, muted)
                elif self.role is DriverRole.TARGET and stored.providers < self.MIN_PROVIDERS:
                    item.setForeground(1, QBrush(QColor(self.theme.WARNING)))
                    item.setToolTip(
                        1,
                        f"Only {stored.providers} providers measure it: a regression on the latest quarter needs "
                        f"{self.MIN_PROVIDERS}. A panel (every quarter) may still fit.",
                    )
                parent.addChild(item)
                self.items[definition.metric] = item
            parent.setExpanded(True)
        self.logger.debug("%d metrics listed for the %s picker.", len(self.items), self.role.value)

    def _metric(self, item: Optional[QTreeWidgetItem]) -> Optional[ProviderMetric]:
        """Get the metric of an item.

        Args:
            item (Optional[QTreeWidgetItem]): The item, maybe a family.

        Returns:
            Optional[ProviderMetric]: Its metric, `None` for a family or no item.
        """
        value = item.data(0, self.METRIC_ROLE) if item is not None else None
        return ProviderMetric(str(value)) if value else None

    def _on_changed(self, _item: QTreeWidgetItem, column: int) -> None:
        """Tell that the picks changed, when a checkbox changes.

        Args:
            _item (QTreeWidgetItem): The item changed.
            column (int): Its column.
        """
        if column == 0:
            self.picks_changed.emit()

    def _on_current(self, current: Optional[QTreeWidgetItem], _previous: Optional[QTreeWidgetItem]) -> None:
        """Show the definition of the metric focused with the keyboard.

        Args:
            current (Optional[QTreeWidgetItem]): The item focused.
            _previous (Optional[QTreeWidgetItem]): The item focused before.
        """
        metric = self._metric(current)
        if metric is not None:
            self.logger.debug("Metric %s focused in the %s picker.", metric.value, self.role.value)
            self.focused.emit(metric.value)

    def _on_entered(self, item: QTreeWidgetItem, _column: int) -> None:
        """Show the definition of the metric hovered.

        Args:
            item (QTreeWidgetItem): The item hovered.
            _column (int): Its column.
        """
        metric = self._metric(item)
        if metric is not None:
            self.focused.emit(metric.value)

    ############################
    # Publicly Exposed Methods #
    ############################

    def picked(self) -> List[ProviderMetric]:
        """Get the metrics checked.

        Returns:
            List[ProviderMetric]: The checked metrics, in the order of the tree.
        """
        return [metric for metric, item in self.items.items() if item.checkState(0) == Qt.CheckState.Checked]

    def set_picked(self, metrics: Sequence[ProviderMetric]) -> None:
        """Check some metrics and clear the others, telling the change once.

        Args:
            metrics (Sequence[ProviderMetric]): The metrics to check.
        """
        wanted = set(metrics)
        self.blockSignals(True)
        try:
            for metric, item in self.items.items():
                item.setCheckState(0, Qt.CheckState.Checked if metric in wanted else Qt.CheckState.Unchecked)
        finally:
            self.blockSignals(False)
        self.logger.debug("%d metrics checked in the %s picker.", len(wanted & set(self.items)), self.role.value)
        self.picks_changed.emit()

    def filter(self, text: str, with_data: bool) -> int:
        """Show only the metrics matching a search, and those with stored measures when asked.

        Args:
            text (str): The words searched in the label, the description, the reading and the family.
            with_data (bool): Whether to hide the metrics without stored measures.

        Returns:
            int: The metrics shown.
        """
        words = text.casefold().split()
        shown = 0
        for index in range(self.topLevelItemCount()):
            parent = self.topLevelItem(index)
            if parent is None:
                continue
            visible = 0
            for child_index in range(parent.childCount()):
                child = parent.child(child_index)
                if child is None:
                    continue
                metric = self._metric(child)
                definition = self.catalog.get(metric) if metric is not None else None
                if definition is None:
                    continue
                haystack = " ".join(
                    [definition.label, definition.description, definition.reading, parent.text(0)]
                ).casefold()
                keep = all(word in haystack for word in words) and (
                    not with_data or definition.metric in self.tooltips.coverage
                )
                child.setHidden(not keep)
                visible += int(keep)
            parent.setHidden(visible == 0)
            if words and visible:
                parent.setExpanded(True)
            shown += visible
        self.logger.debug("%d metrics shown for the search %r (with data only: %s).", shown, text, with_data)
        return shown

    def uncheck(self, metric: ProviderMetric) -> None:
        """Clear the checkbox of a metric.

        Args:
            metric (ProviderMetric): The metric.
        """
        item = self.items.get(metric)
        if item is None:
            self.logger.warning(
                "The metric %s is not in the %s picker: nothing cleared.", metric.value, self.role.value
            )
            return
        item.setCheckState(0, Qt.CheckState.Unchecked)
