from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.analysis.compounding.cards.report_table import ReportTable


class ChartDrawer(QWidget):
    """A chart over its table, the table folded by default so that the chart takes the whole height.

    Attributes:
        CHART_SHARE (ClassVar[int]): The chart's share of the height while the table is open, in percent.
        TABLE_TITLE (ClassVar[str]): The tab of the table, beside the details.
        chart (QWidget): The chart.
        table (ReportTable): Every number of the chart.
        details (Optional[QWidget]): What the chart cannot say (a tab beside the table), `None` without.
        bottom (QWidget): What folds under the chart: the table, or the table and the details as two tabs.
        splitter (QSplitter): The chart over the table (the splitter draggable while open).
        toggle (QToolButton): Opens or folds the table.
        summary (QLabel): A one-line summary of the details, beside the toggle.
        reopen (bool): Whether the table was open when the chart was focused (opened again after).
        logger (Logger): The drawer logger.

    Notes:
        - The table and the details fold behind one toggle, on one row: while folded, the chart takes every row but
          that one.
    """

    CHART_SHARE: ClassVar[int] = 62
    TABLE_TITLE: ClassVar[str] = "Table"

    def __init__(
        self,
        chart: QWidget,
        table: ReportTable,
        details: Optional[QWidget] = None,
        details_title: str = "Details",
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the drawer, its table folded.

        Args:
            chart (QWidget): The chart.
            table (ReportTable): The table (built with `fitted=False`, to follow the splitter).
            details (Optional[QWidget]): What the chart cannot say, a tab beside the table, if any.
            details_title (str): The tab of the details.
            logger (Optional[Logger]): The drawer logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.chart, self.table, self.details = chart, table, details
        self.bottom: QWidget = table
        if details is not None:
            tabs = QTabWidget()
            tabs.setDocumentMode(True)
            tabs.addTab(table, self.TABLE_TITLE)
            tabs.addTab(details, details_title)
            self.bottom = tabs
        self.splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter.addWidget(chart)
        self.splitter.addWidget(self.bottom)
        self.splitter.setCollapsible(0, False)
        self.toggle = QToolButton()
        self.toggle.setObjectName("chartTool")
        self.toggle.setToolTip("Show every number of the chart in a table under it, or fold the table")
        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.summary.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.addWidget(self.toggle)
        bar.addWidget(self.summary, 1)
        self.reopen = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        layout.addWidget(self.splitter, 1)
        layout.addLayout(bar)
        self.toggle.clicked.connect(lambda: self.set_open(not self.is_open()))
        self.set_open(False)
        self.logger.debug("Chart drawer built, its table folded.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_open(self, opened: bool) -> None:
        """Open or fold the table.

        Args:
            opened (bool): Whether the table is shown.
        """
        self.bottom.setVisible(opened)
        if opened:
            total = max(self.splitter.height(), 100)
            self.splitter.setSizes([total * self.CHART_SHARE // 100, total * (100 - self.CHART_SHARE) // 100])
        rows = self.table.rowCount()
        shown = "the table and the details" if self.details is not None else "the table"
        self.toggle.setText(f"{'▾ Fold' if opened else '▸ Show'} {shown} ({rows} rows)")
        self.logger.debug("Table of the chart %s.", "opened" if opened else "folded")

    def is_open(self) -> bool:
        """Say whether the table is shown.

        Returns:
            bool: Whether it is.
        """
        return not self.bottom.isHidden()

    def refresh(self) -> None:
        """Update the row count on the toggle after the table changed."""
        self.set_open(self.is_open())

    def set_focused(self, focused: bool) -> None:
        """Show the chart alone (the table folded, the toggle row hidden), or the toggle row back.

        Args:
            focused (bool): Whether only the chart is shown.
        """
        if focused and not self.toggle.isHidden():
            self.reopen = self.is_open()
            self.set_open(False)
        elif not focused and self.reopen:
            self.reopen = False
            self.set_open(True)
        self.toggle.setVisible(not focused)
        self.summary.setVisible(not focused)
        self.logger.debug("Chart drawer %s.", "focused" if focused else "unfocused")

    def set_summary(self, text: str) -> None:
        """Say in one line what the details hold, beside the toggle.

        Args:
            text (str): The summary (its full text also the tooltip).
        """
        self.summary.setText(text)
        self.summary.setToolTip(text)
        self.logger.debug("Drawer summary: %s", text)
