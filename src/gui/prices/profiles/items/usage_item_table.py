from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from pydantic import JsonValue
from PyQt6 import sip
from PyQt6.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

# First Party Imports.
from gui.prices.profiles.items.usage_item_row import UsageItemRow
from models.cloud.prices.profiles.usage_item import UsageItem


class UsageItemTable(QTableWidget):
    """The items of a usage profile, one row of pickers each: what is consumed per month, and how it is priced.

    Attributes:
        COLUMNS (ClassVar[List[Tuple[str, str, int]]]): The title, the tooltip and the width of each column.
        STRETCHED (ClassVar[int]): The column taking the room left (the concept).
        ROW_HEIGHT (ClassVar[int]): The height of a row, room for its pickers.
        concepts (List[str]): The concept names offered.
        families (List[str]): The price families offered.
        systems (List[str]): The operating systems and engines offered.
        rows (List[UsageItemRow]): The editors of each row, in order.
        logger (Logger): The table logger.

    Notes:
        A row is selected when one of its pickers takes the focus, so that Duplicate and Remove act on the item
        being typed.
    """

    COLUMNS: ClassVar[List[Tuple[str, str, int]]] = [
        ("Label", "What the item stands for, e.g. Web servers", 170),
        ("Concept", "The service concept priced (Correspondences tab): type to search, then pick one", 230),
        ("Family", "The price family priced instead of a concept, e.g. Compute Instance", 150),
        ("Unit", "The unit of the quantity: hour for a machine, gib-month for storage, gib for traffic", 100),
        ("Quantity", "The quantity per month in the unit (one machine all month is 730 hours)", 110),
        ("Min vCPU", "The least vCPU of a candidate price (— for none)", 80),
        ("Min memory", "The least memory of a candidate price, in GiB (— for none)", 95),
        ("Min storage", "The least storage of a candidate price, in GiB (— for none)", 95),
        ("OS / engine", "The operating system or engine the price must name (Windows takes Windows Server)", 110),
        ("Model", "The pricing model wanted: on demand, spot, reserved…", 110),
        ("Term", "The commitment term wanted (none, 1y, 3y…)", 70),
    ]
    STRETCHED: ClassVar[int] = 1
    ROW_HEIGHT: ClassVar[int] = 34

    def __init__(
        self,
        concepts: Sequence[str],
        families: Sequence[str],
        systems: Sequence[str],
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the table, without rows.

        Args:
            concepts (Sequence[str]): The concept names offered.
            families (Sequence[str]): The price families offered.
            systems (Sequence[str]): The operating systems and engines offered.
            logger (Optional[Logger]): The table logger.
        """
        super().__init__(0, len(self.COLUMNS))
        self.logger = logger if logger else getLogger(__name__)
        self.concepts = list(concepts)
        self.families = list(families)
        self.systems = list(systems)
        self.rows: List[UsageItemRow] = []
        header = self.horizontalHeader()
        for column, (title, tooltip, width) in enumerate(self.COLUMNS):
            item = QTableWidgetItem(title)
            item.setToolTip(tooltip)
            self.setHorizontalHeaderItem(column, item)
            self.setColumnWidth(column, width)
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.setSectionResizeMode(self.STRETCHED, QHeaderView.ResizeMode.Stretch)
            header.setMinimumSectionSize(60)
        rows = self.verticalHeader()
        if rows is not None:
            rows.setDefaultSectionSize(self.ROW_HEIGHT)
            rows.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        application = QApplication.instance()
        if isinstance(application, QApplication):
            application.focusChanged.connect(self._on_focus)
        self.logger.debug("Usage items table built with %d concepts offered.", len(self.concepts))

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_focus(self, former: Optional[QWidget], current: Optional[QWidget]) -> None:
        """Select the row whose picker took the focus.

        Args:
            former (Optional[QWidget]): The widget which lost the focus.
            current (Optional[QWidget]): The widget which took it.
        """
        if current is None or sip.isdeleted(self):
            return
        for number, row in enumerate(self.rows):
            if any(widget is current or widget.isAncestorOf(current) for widget in row.widgets()):
                if number != self.currentRow():
                    self.selectRow(number)
                return

    def _insert(self, position: int, values: Optional[Dict[str, JsonValue]]) -> UsageItemRow:
        """Insert a row of editors.

        Args:
            position (int): Where.
            values (Optional[Dict[str, JsonValue]]): The item shown, a new item (one machine all month) when
                `None`.

        Returns:
            UsageItemRow: The editors of the row.
        """
        row = UsageItemRow(self.concepts, self.families, self.systems, self.logger)
        if values is not None:
            row.load(values)
        self.rows.insert(position, row)
        self.insertRow(position)
        for column, widget in enumerate(row.widgets()):
            self.setCellWidget(position, column, widget)
        self.selectRow(position)
        return row

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_items(self, items: Sequence[UsageItem]) -> None:
        """Show the items of a profile, replacing the rows.

        Args:
            items (Sequence[UsageItem]): The items.
        """
        self.setRowCount(0)
        self.rows.clear()
        for item in items:
            self._insert(len(self.rows), item.model_dump(mode="json"))
        self.logger.debug("%d usage items shown.", len(items))

    def add_item(self) -> UsageItemRow:
        """Add a new item at the end (one machine all month), selected.

        Returns:
            UsageItemRow: Its editors.
        """
        row = self._insert(len(self.rows), None)
        row.label.setFocus()
        self.logger.debug("Usage item added: %d items.", len(self.rows))
        return row

    def duplicate_item(self) -> Optional[UsageItemRow]:
        """Copy the selected item below it.

        Returns:
            Optional[UsageItemRow]: The editors of the copy, `None` when no item is selected.
        """
        current = self.currentRow()
        if not 0 <= current < len(self.rows):
            self.logger.warning("No usage item selected to duplicate.")
            return None
        row = self._insert(current + 1, self.rows[current].raw())
        self.logger.debug("Usage item %d duplicated.", current + 1)
        return row

    def remove_item(self) -> bool:
        """Remove the selected item.

        Returns:
            bool: Whether one was selected.
        """
        current = self.currentRow()
        if not 0 <= current < len(self.rows):
            self.logger.warning("No usage item selected to remove.")
            return False
        self.removeRow(current)
        self.rows.pop(current)
        if self.rows:
            self.selectRow(min(current, len(self.rows) - 1))
        self.logger.debug("Usage item %d removed: %d items left.", current + 1, len(self.rows))
        return True

    def raws(self) -> List[Dict[str, JsonValue]]:
        """Read the items typed, to be validated by `UsageItem`.

        Returns:
            List[Dict[str, JsonValue]]: The raw items, in order.
        """
        return [row.raw() for row in self.rows]

    def unknown_concepts(self) -> List[Tuple[int, str]]:
        """List the items naming a concept that is not one of the list.

        Returns:
            List[Tuple[int, str]]: The number (from 1) and the text of each.
        """
        return [
            (number, row.concept.currentText().strip())
            for number, row in enumerate(self.rows, start=1)
            if not row.concept.is_known()
        ]
