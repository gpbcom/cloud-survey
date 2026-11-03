from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.analysis.drivers.notes.criterion_tooltip import CriterionTooltip
from gui.analysis.drivers.pickers.definition_view import DefinitionView
from gui.theme import Theme
from models.drivers.enums import DriverCard, DriverRole, ProviderMetric
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.results.correlation_cell import CorrelationCell
from models.drivers.results.driver_result import DriverResult


class DriverComparison(QWidget):
    """The correlation of every criterion with every target of the last run, side by side, with their definitions.

    Attributes:
        SIGNIFICANT (ClassVar[float]): The q-value below which a correlation is marked significant.
        STRONG (ClassVar[float]): The q-value below which it is marked strongly significant.
        MIN_ALPHA (ClassVar[int]): The opacity of the colour of a null correlation (0 to 255).
        DEFINITION_WIDTH (ClassVar[int]): The width the definition cards open at, in pixels.
        target_picked (pyqtSignal): Emitted with the position of the target of a double-clicked cell.
        view_requested (pyqtSignal): Emitted with the key of the view to show once a cell is double-clicked.
        theme (Theme): The application theme.
        catalog (MetricCatalog): The names of the metrics.
        tooltips (CriterionTooltip): Writes the definition of each criterion and target.
        message (QLabel): What the matrix shows, or why it is empty.
        table (QTableWidget): A row per criterion, a column per target.
        criterion_card (DefinitionView): The definition of the criterion of the cell hovered or selected.
        target_card (DefinitionView): The definition of the target of the cell hovered or selected.
        criteria (List[ProviderMetric]): The criterion of each row.
        targets (List[ProviderMetric]): The target of each column.
        logger (Logger): The view logger.

    Notes:
        A cell is the Spearman correlation, coloured green when positive and red when negative, the stronger the
        darker, with `*` below a q-value of 5% and `**` below 1%. A blank cell is a criterion left out of that
        target's run (the target itself, or not correlatable). Every row and column header explains its metric in its
        tooltip, and the cards beside the matrix define the criterion and the target of the cell hovered or selected.
        A double-click opens that target's results.
    """

    SIGNIFICANT: ClassVar[float] = 0.05
    STRONG: ClassVar[float] = 0.01
    MIN_ALPHA: ClassVar[int] = 30
    DEFINITION_WIDTH: ClassVar[int] = 420

    target_picked = pyqtSignal(int)
    view_requested = pyqtSignal(str)

    def __init__(
        self, theme: Theme, catalog: MetricCatalog, tooltips: CriterionTooltip, logger: Optional[Logger] = None
    ) -> None:
        """Build the empty matrix and its definition cards.

        Args:
            theme (Theme): The application theme.
            catalog (MetricCatalog): The names of the metrics.
            tooltips (CriterionTooltip): The writer of the definitions.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.theme, self.catalog, self.tooltips = theme, catalog, tooltips
        self.logger = logger if logger else getLogger(__name__)
        self.criteria: List[ProviderMetric] = []
        self.targets: List[ProviderMetric] = []
        self.message = QLabel(
            "Pick several targets, then Run: each criterion's correlation with each target shows here."
        )
        self.message.setObjectName("muted")
        self.message.setWordWrap(True)
        self.table = QTableWidget(0, 0)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setMouseTracking(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)  # type: ignore[union-attr]
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)  # type: ignore[union-attr]
        self.criterion_card = DefinitionView(theme, tooltips, DriverRole.CRITERION, self.logger)
        self.target_card = DefinitionView(theme, tooltips, DriverRole.TARGET, self.logger)
        cards = QWidget()
        cards_layout = QVBoxLayout(cards)
        cards_layout.setContentsMargins(0, 0, 0, 0)
        cards_layout.setSpacing(6)
        cards_layout.addWidget(self.criterion_card, 1)
        cards_layout.addWidget(self.target_card, 1)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.table)
        splitter.addWidget(cards)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([self.DEFINITION_WIDTH * 2, self.DEFINITION_WIDTH])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.message)
        layout.addWidget(splitter, 1)
        self.table.cellEntered.connect(self._on_cell)
        self.table.currentCellChanged.connect(self._on_current)
        self.table.cellDoubleClicked.connect(self._on_open)
        self.logger.debug("Comparison of the targets ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _stars(self, cell: CorrelationCell) -> str:
        """Mark the significance of a correlation.

        Args:
            cell (CorrelationCell): The correlation.

        Returns:
            str: `**`, `*` or nothing.
        """
        return "**" if cell.q_value < self.STRONG else "*" if cell.q_value < self.SIGNIFICANT else ""

    def _item(self, cell: CorrelationCell, target: ProviderMetric) -> QTableWidgetItem:
        """Build the cell of a correlation, coloured by its sign and strength.

        Args:
            cell (CorrelationCell): The correlation.
            target (ProviderMetric): Its target.

        Returns:
            QTableWidgetItem: The cell.
        """
        item = QTableWidgetItem(f"{cell.rho:+.2f}{self._stars(cell)}")
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        color = QColor(self.theme.DRIVER_POSITIVE if cell.rho >= 0 else self.theme.DRIVER_NEGATIVE)
        color.setAlpha(self.MIN_ALPHA + int((255 - self.MIN_ALPHA) * min(abs(cell.rho), 1.0) * 0.8))
        item.setBackground(QBrush(color))
        interval = f" [{cell.low:+.2f}, {cell.high:+.2f}]" if cell.low is not None and cell.high is not None else ""
        direction = "goes with a higher" if cell.rho >= 0 else "goes with a lower"
        item.setToolTip(
            f"<b>{self.catalog.label(cell.criterion)}</b> {direction} <b>{self.catalog.label(target)}</b>.<br>"
            f"Spearman rho {cell.rho:+.2f}{interval}, q {cell.q_value:.3f}, {cell.observations} observations.<br>"
            "Their definitions are beside the matrix. Double-click for the results of this target."
        )
        return item

    def _header(self, metric: ProviderMetric, role: DriverRole) -> QTableWidgetItem:
        """Build the header of a row or a column: the metric's name, its definition in the tooltip.

        Args:
            metric (ProviderMetric): The criterion or the target.
            role (DriverRole): Criterion (a row) or target (a column).

        Returns:
            QTableWidgetItem: The header.
        """
        header = QTableWidgetItem(self.catalog.label(metric))
        header.setToolTip(self.tooltips.metric(metric, role))
        return header

    def _define(self, row: int, column: int) -> None:
        """Show the definitions of the criterion and the target of a cell.

        Args:
            row (int): The row (the criterion).
            column (int): The column (the target).
        """
        if 0 <= row < len(self.criteria):
            self.criterion_card.show_metric(self.criteria[row])
        if 0 <= column < len(self.targets):
            self.target_card.show_metric(self.targets[column])

    def _on_cell(self, row: int, column: int) -> None:
        """Define the criterion and the target of the cell hovered.

        Args:
            row (int): The row hovered.
            column (int): The column hovered.
        """
        self._define(row, column)

    def _on_current(self, row: int, column: int, _previous_row: int, _previous_column: int) -> None:
        """Define the criterion and the target of the cell selected (with the mouse or the keyboard).

        Args:
            row (int): The row selected.
            column (int): The column selected.
            _previous_row (int): The row selected before.
            _previous_column (int): The column selected before.
        """
        self.logger.debug("Comparison cell %d, %d selected.", row, column)
        self._define(row, column)

    def _on_open(self, row: int, column: int) -> None:
        """Open the results of the target of a double-clicked cell.

        Args:
            row (int): The row double-clicked.
            column (int): The column double-clicked (the target).
        """
        self.logger.info("Results of the target %d opened from the comparison (row %d).", column, row)
        self.target_picked.emit(column)
        self.view_requested.emit(DriverCard.RESULTS.value)

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_results(self, results: List[DriverResult]) -> None:
        """Show the correlations of the results of a run.

        Args:
            results (List[DriverResult]): One result per target, in the order of the targets.
        """
        if not results:
            self.logger.warning("No result to compare: the comparison is empty.")
        criteria: List[ProviderMetric] = []
        for result in results:
            criteria += [metric for metric in result.query.criteria if metric not in criteria]
        cells: List[Dict[ProviderMetric, CorrelationCell]] = [
            {cell.criterion: cell for cell in result.correlations} for result in results
        ]
        self.criteria, self.targets = criteria, [result.query.target for result in results]
        self.table.clear()
        self.table.setRowCount(len(criteria))
        self.table.setColumnCount(len(results))
        for column, target in enumerate(self.targets):
            self.table.setHorizontalHeaderItem(column, self._header(target, DriverRole.TARGET))
        for row, criterion in enumerate(criteria):
            self.table.setVerticalHeaderItem(row, self._header(criterion, DriverRole.CRITERION))
        for column, by_criterion in enumerate(cells):
            for row, criterion in enumerate(criteria):
                cell = by_criterion.get(criterion)
                if cell is not None:
                    self.table.setItem(row, column, self._item(cell, self.targets[column]))
        significant = sum(1 for one in cells for cell in one.values() if cell.q_value < self.SIGNIFICANT)
        self.message.setText(
            f"{len(criteria)} criteria against {len(results)} targets: {significant} significant correlations "
            "(* q < 5%, ** q < 1%). Green goes with a higher target, red with a lower one. Hover or select a cell for "
            "the definitions of its criterion and target, double-click it for that target's results."
            if results
            else "No result yet."
        )
        if criteria and self.targets:
            self._define(0, 0)
        self.logger.info(
            "Comparison of %d criteria and %d targets shown (%d significant).", len(criteria), len(results), significant
        )
