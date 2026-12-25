from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

# First Party Imports.
from scripts.research.regulation_paper.gui.style.palette import VerdictPalette
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult


class ClaimTable(QTableWidget):
    """The claims of the paper, one row each: the verdict, the claim, the paper's figure and the data's.

    Attributes:
        HEADERS (ClassVar[List[str]]): The column titles.
        RESIZE (ClassVar[List[QHeaderView.ResizeMode]]): How each column is sized.
        palette_ (VerdictPalette): The verdict colours.
        logger (Logger): The table logger.
    """

    HEADERS: ClassVar[List[str]] = ["#", "Verdict", "Claim", "Paper", "Project data"]
    RESIZE: ClassVar[List[QHeaderView.ResizeMode]] = [
        QHeaderView.ResizeMode.ResizeToContents,
        QHeaderView.ResizeMode.ResizeToContents,
        QHeaderView.ResizeMode.Stretch,
        QHeaderView.ResizeMode.Stretch,
        QHeaderView.ResizeMode.Stretch,
    ]

    def __init__(
        self, palette: VerdictPalette, parent: Optional[QWidget] = None, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the table, empty.

        Args:
            palette (VerdictPalette): The verdict colours.
            parent (Optional[QWidget]): The parent widget.
            logger (Optional[Logger]): The table logger.
        """
        super().__init__(0, len(self.HEADERS), parent)
        self.logger = logger if logger else getLogger(__name__)
        self.palette_ = palette
        self.setHorizontalHeaderLabels(self.HEADERS)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setWordWrap(True)
        self.setShowGrid(False)
        self.setAlternatingRowColors(False)
        rows, header = self.verticalHeader(), self.horizontalHeader()
        if rows is not None:
            rows.setVisible(False)
        if header is not None:
            for column, mode in enumerate(self.RESIZE):
                header.setSectionResizeMode(column, mode)
            header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    ############################
    # Internal Helpers Methods #
    ############################

    def _item(self, text: str, color: Optional[QColor] = None, bold: bool = False) -> QTableWidgetItem:
        """Make a cell.

        Args:
            text (str): Its text.
            color (Optional[QColor]): Its text colour, the theme's when `None`.
            bold (bool): Whether its text is bold.

        Returns:
            QTableWidgetItem: The cell, its full text as tooltip.
        """
        self.logger.debug("Make a cell (text=%s, bold=%s).", text, bold)
        item = QTableWidgetItem(text)
        item.setToolTip(text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if color is not None:
            item.setForeground(color)
        if bold:
            font = QFont(item.font())
            font.setBold(True)
            item.setFont(font)
        return item

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_result(self, row: int, result: ClaimResult) -> None:
        """Write the result of a claim in its row, adding rows up to it.

        Args:
            row (int): The claim's row.
            result (ClaimResult): Its result.
        """
        self.logger.info("Write the result of a claim in its row, adding rows up to it (row=%s).", row)
        if row >= self.rowCount():
            self.setRowCount(row + 1)
        color = self.palette_.color(result.verdict)
        self.setItem(row, 0, self._item(str(row + 1)))
        self.setItem(row, 1, self._item(f"●  {result.verdict.label}", color, bold=True))
        self.setItem(row, 2, self._item(result.title, bold=True))
        self.setItem(row, 3, self._item(result.paper_value))
        self.setItem(row, 4, self._item(result.observed or "…"))
        self.resizeRowToContents(row)

    def selected_row(self) -> Optional[int]:
        """Get the row selected.

        Returns:
            Optional[int]: Its index, `None` when none is.
        """
        self.logger.info("Get the row selected.")
        model = self.selectionModel()
        rows = model.selectedRows() if model is not None else []
        return rows[0].row() if rows else None
