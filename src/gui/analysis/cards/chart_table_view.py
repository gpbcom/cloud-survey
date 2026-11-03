from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Optional

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QSplitter, QWidget

# First Party Imports.
from gui.analysis.compounding.cards.report_table import ReportTable


class ChartTableView(QSplitter):
    """A view of results: their chart over their full table, the splitter between them draggable.

    Attributes:
        chart (QWidget): The chart of the results.
        table (ReportTable): Every number of the results (as tall as its place, it scrolls).
        logger (Logger): The view logger.

    Notes:
        The chart shows the trend at a glance, the table keeps every number: nothing is lost to the chart.
    """

    def __init__(self, chart: QWidget, table: ReportTable, logger: Optional[Logger] = None) -> None:
        """Build the view.

        Args:
            chart (QWidget): The chart.
            table (ReportTable): The table (built with `fitted=False`, to follow the splitter).
            logger (Optional[Logger]): The view logger.
        """
        super().__init__(Qt.Orientation.Vertical)
        self.logger = logger if logger else getLogger(__name__)
        self.chart, self.table = chart, table
        if table.fitted:
            self.logger.warning("A table fitted to its rows is put under a chart: it will not follow the splitter.")
        self.setChildrenCollapsible(False)
        self.addWidget(chart)
        self.addWidget(table)
        self.setStretchFactor(0, 3)
        self.setStretchFactor(1, 2)
        self.logger.debug("Chart and table view built.")
