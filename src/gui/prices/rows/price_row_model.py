from __future__ import annotations

# Standard Library Imports.
import json
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Union

# Third Party Imports.
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PyQt6.QtGui import QColor, QFont

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.prices.rows.price_layouts import PriceLayouts
from gui.theme import Theme
from models.storage.enums import StorageTable

type PriceIndex = Union[QModelIndex, QPersistentModelIndex]
type PriceCell = Optional[Union[str, int, QColor, QFont]]


class PriceRowModel(QAbstractTableModel):
    """The rows of a page of a price table: one line per price, free tier, profile, source or quote.

    Attributes:
        TOOLTIP_CHARACTERS (ClassVar[int]): The characters of a row shown in its tooltip at most.
        theme (Theme): The application theme.
        layouts (PriceLayouts): What each table shows.
        table (StorageTable): The table shown.
        rows (List[CuratedRowValues]): The rows of the page, as dumped.
        logger (Logger): The model logger.

    Notes:
        The rows a person changed are bold (`edited`), the former rows of a price or a free tier (closed, kept in
        the history) muted. A row's tooltip is the whole row, as JSON. The accessors run for each painted cell:
        they do not log, `set_rows` does.
    """

    TOOLTIP_CHARACTERS: ClassVar[int] = 1500

    def __init__(self, theme: Theme, table: StorageTable, logger: Optional[Logger] = None) -> None:
        """Build an empty model.

        Args:
            theme (Theme): The application theme.
            table (StorageTable): The table shown.
            logger (Optional[Logger]): The model logger.
        """
        super().__init__()
        self.theme = theme
        self.table = table
        self.logger = logger if logger else getLogger(__name__)
        self.layouts = PriceLayouts(self.logger)
        self.rows: List[CuratedRowValues] = []

    ############################
    # Internal Helpers Methods #
    ############################

    def _tooltip(self, row: CuratedRowValues) -> str:
        """Write the tooltip of a row.

        Args:
            row (CuratedRowValues): The row.

        Returns:
            str: The row as indented JSON, shortened.
        """
        text = json.dumps(row, ensure_ascii=False, indent=2)
        return text if len(text) <= self.TOOLTIP_CHARACTERS else text[: self.TOOLTIP_CHARACTERS] + "\u2026"

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_rows(self, rows: List[CuratedRowValues]) -> None:
        """Show the rows of a page.

        Args:
            rows (List[CuratedRowValues]): The rows, as dumped.
        """
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()
        edited = sum(1 for row in self.rows if row.get("edited"))
        self.logger.debug("%d %s rows shown, %d changed by hand.", len(self.rows), self.table.value, edited)

    def row(self, number: int) -> Optional[CuratedRowValues]:
        """Get a row shown.

        Args:
            number (int): Its line.

        Returns:
            Optional[CuratedRowValues]: The row, `None` outside of the page.
        """
        return self.rows[number] if 0 <= number < len(self.rows) else None

    def rowCount(self, parent: Optional[PriceIndex] = None) -> int:
        """Get the number of rows (Qt override).

        Args:
            parent (Optional[PriceIndex]): The parent index, rows only exist at the top level.

        Returns:
            int: The rows of the page.
        """
        return 0 if parent is not None and parent.isValid() else len(self.rows)

    def columnCount(self, parent: Optional[PriceIndex] = None) -> int:
        """Get the number of columns (Qt override).

        Args:
            parent (Optional[PriceIndex]): The parent index, columns only exist at the top level.

        Returns:
            int: The columns of the table.
        """
        return 0 if parent is not None and parent.isValid() else len(self.layouts.COLUMNS[self.table])

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Optional[str]:
        """Get a column header (Qt override).

        Args:
            section (int): The column.
            orientation (Qt.Orientation): Only the horizontal headers have a text.
            role (int): Only the display role has a text.

        Returns:
            Optional[str]: The header, `None` otherwise.
        """
        columns = self.layouts.COLUMNS[self.table]
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return columns[section][0] if 0 <= section < len(columns) else None
        return None

    def data(self, index: PriceIndex, role: int = Qt.ItemDataRole.DisplayRole) -> PriceCell:
        """Get a cell (Qt override).

        Args:
            index (PriceIndex): The cell.
            role (int): The role.

        Returns:
            PriceCell: The text, the tooltip (the whole row), the alignment of a number, the bold font of a row
                changed by hand, the muted colour of a former row.
        """
        row = self.row(index.row()) if index.isValid() else None
        columns = self.layouts.COLUMNS[self.table]
        if row is None or not 0 <= index.column() < len(columns):
            return None
        field = columns[index.column()][1]
        match role:
            case Qt.ItemDataRole.DisplayRole:
                return self.layouts.cell(row, field)
            case Qt.ItemDataRole.ToolTipRole:
                return self._tooltip(row)
            case Qt.ItemDataRole.TextAlignmentRole if field in self.layouts.NUMBERS:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            case Qt.ItemDataRole.FontRole if row.get("edited"):
                font = QFont()
                font.setBold(True)
                return font
            case Qt.ItemDataRole.ForegroundRole if not self.layouts.is_current(self.table, row):
                return QColor(self.theme.TEXT_MUTED)
            case _:
                return None
