from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.prices.rows.price_layouts import PriceLayouts


class ResultTable(QTableWidget):
    """A read-only table of the results of a price analysis (unit prices, free offers, workload costs).

    Attributes:
        columns (List[Tuple[str, str]]): The header and the field of each column.
        layouts (PriceLayouts): Writes the cells as the price tables do (numbers without trailing zeros).
        rows (List[CuratedRowValues]): The rows shown, as dumped.
        logger (Logger): The table logger.

    Notes:
        A result is a model dumped as JSON: each column shows one of its fields, numbers aligned right, and the
        tooltip of a row cell its whole text.
    """

    def __init__(self, columns: Sequence[Tuple[str, str]], logger: Optional[Logger] = None) -> None:
        """Build an empty table.

        Args:
            columns (Sequence[Tuple[str, str]]): The header and the field of each column.
            logger (Optional[Logger]): The table logger.
        """
        super().__init__(0, len(columns))
        self.logger = logger if logger else getLogger(__name__)
        self.columns = list(columns)
        self.layouts = PriceLayouts(self.logger)
        self.rows: List[CuratedRowValues] = []
        self.setHorizontalHeaderLabels([header for header, _ in self.columns])
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setWordWrap(False)
        self.setAlternatingRowColors(True)
        vertical = self.verticalHeader()
        if vertical is not None:
            vertical.setVisible(False)
        header = self.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.setStretchLastSection(True)
        self.logger.debug("Result table of %d columns built.", len(self.columns))

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_rows(self, rows: Sequence[CuratedRowValues]) -> None:
        """Show results.

        Args:
            rows (Sequence[CuratedRowValues]): The results, as dumped.
        """
        self.rows = list(rows)
        self.clearContents()
        self.setRowCount(len(self.rows))
        for line, row in enumerate(self.rows):
            for column, (_, field) in enumerate(self.columns):
                text = self.layouts.cell(row, field)
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if field in self.layouts.NUMBERS:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.setItem(line, column, item)
        self.resizeColumnsToContents()
        self.logger.debug("%d results shown.", len(self.rows))

    def selected(self) -> Optional[CuratedRowValues]:
        """Get the selected result.

        Returns:
            Optional[CuratedRowValues]: The result, `None` without selection.
        """
        selection = self.selectionModel()
        indexes = selection.selectedRows() if selection is not None else []
        line = indexes[0].row() if indexes else -1
        return self.rows[line] if 0 <= line < len(self.rows) else None
