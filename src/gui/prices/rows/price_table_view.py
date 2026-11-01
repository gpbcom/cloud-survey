from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple, Type

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.catalogues.rows.row_editor_dialog import RowEditorDialog
from gui.prices.filters.price_filter_bar import PriceFilterBar
from gui.prices.rows.price_edits import PriceEdits
from gui.prices.rows.price_layouts import PriceLayouts
from gui.prices.rows.price_pager import PricePager
from gui.prices.rows.price_row_model import PriceRowModel
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.storage.enums import StorageTable
from storage.exception import StorageError
from storage.mappers.row_store import RowValue


class PriceTableView(QWidget):
    """A price table read a page at a time, filtered, its rows created, changed and deleted by hand.

    Attributes:
        EDITOR (ClassVar[Type[RowEditorDialog]]): The form of a row (the Catalogues manager's, generated from the
            row's model and validated by it).
        edited (pyqtSignal): Emitted with what was written, once a change made by hand is written.
        row_selected (pyqtSignal): Emitted with the row selected (as dumped), or an empty one when none is.
        theme (Theme): The application theme.
        loop (StorageLoop): The storage thread of the GUI.
        table (StorageTable): The table shown.
        layouts (PriceLayouts): What each table shows.
        edits (PriceEdits): The reads and writes of the table.
        fixed (Dict[str, List[RowValue]]): The filters of the selection (e.g. the selected service's product),
            over the filters chosen.
        defaults (CuratedRowValues): The values a new row of the selection starts from.
        active (bool): Whether the table has something to show (a selection, or no selection needed).
        generation (int): The number of reads asked for, so that only the latest one is shown.
        filter_bar (Optional[PriceFilterBar]): The filters chosen, `None` without filters.
        model (PriceRowModel): The rows of the page.
        view (QTableView): Shows them.
        pager (PricePager): Moves a page at a time.
        new_button, edit_button, delete_button (QPushButton): Create, change or delete a row.
        status_label (QLabel): What happened last, or why the table is empty.
        logger (Logger): The view logger.

    Notes:
        - A page is read in the storage thread: an answer for an older read (another selection, other filters) is
          dropped.
        - A row is created or changed in the form of its model, then written in the storage thread
          (`PriceEdits`): a price or a free tier changed by hand is revised (its former row kept in the history),
          and deleting a crawled one closes it, once confirmed. The page is read again after each write.
    """

    EDITOR: ClassVar[Type[RowEditorDialog]] = RowEditorDialog

    edited = pyqtSignal(str)
    row_selected = pyqtSignal(dict)

    def __init__(
        self,
        theme: Theme,
        loop: StorageLoop,
        table: StorageTable,
        filters: Sequence[str] = (),
        active: bool = True,
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the table, read by `reload` (or `set_fixed`).

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            table (StorageTable): The table shown.
            filters (Sequence[str]): The columns filtered by the person.
            active (bool): Whether it shows rows without a selection (the Prices manager), else it waits for
                `set_fixed`.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.theme = theme
        self.loop = loop
        self.table = table
        self.layouts = PriceLayouts(self.logger)
        self.edits = PriceEdits(self.logger)
        self.fixed: Dict[str, List[RowValue]] = {}
        self.defaults: CuratedRowValues = {}
        self.active = active
        self.generation = 0
        self.filter_bar: Optional[PriceFilterBar] = None
        if filters or table in self.layouts.HISTORY:
            self.filter_bar = PriceFilterBar(filters, table in self.layouts.HISTORY, self.logger)
        self.model = PriceRowModel(theme, table, self.logger)
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setWordWrap(False)
        self.view.setAlternatingRowColors(True)
        header = self.view.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            header.setStretchLastSection(True)
        self.pager = PricePager(self.logger)
        self.new_button = QPushButton("New\u2026")
        self.edit_button = QPushButton("Edit\u2026")
        self.delete_button = QPushButton("Delete")
        self.status_label = QLabel()
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        self._build_layout()
        self._connect()
        self._update_buttons()
        self.logger.debug("Price table view of %s built.", table.value)

    ############################
    # Internal Helpers Methods #
    ############################

    def _build_layout(self) -> None:
        """Lay the filters, the table, the pager and the buttons out."""
        title = self.layouts.TITLES[self.table].lower()
        self.new_button.setToolTip(f"Create a row of the {title} by hand")
        self.edit_button.setToolTip("Change the selected row (or double-click it)")
        self.delete_button.setToolTip("Delete the selected row (a crawled price or free tier is closed instead)")
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        for button in (self.new_button, self.edit_button, self.delete_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        if self.filter_bar is not None:
            layout.addWidget(self.filter_bar)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.pager)
        layout.addLayout(buttons)
        layout.addWidget(self.status_label)
        self.logger.debug("Price table view of %s laid out (filters: %s).", self.table.value, bool(self.filter_bar))

    def _selected(self) -> Optional[CuratedRowValues]:
        """Get the selected row.

        Returns:
            Optional[CuratedRowValues]: The row, `None` without selection.
        """
        selection = self.view.selectionModel()
        rows = selection.selectedRows() if selection is not None else []
        return self.model.row(rows[0].row()) if rows else None

    def _update_buttons(self) -> None:
        """Enable the buttons the table and its selection allow."""
        selected = self._selected() is not None
        self.new_button.setEnabled(self.active)
        self.edit_button.setEnabled(self.active and selected)
        self.delete_button.setEnabled(self.active and selected)

    def _on_selection(self) -> None:
        """Tell which row is selected, and enable the buttons it allows."""
        self._update_buttons()
        row = self._selected()
        self.logger.debug("Selection of the %s changed: %s.", self.table.value, "a row" if row is not None else "none")
        self.row_selected.emit(dict(row) if row is not None else {})

    def _filters(self) -> Dict[str, List[RowValue]]:
        """Get the filters of the reads.

        Returns:
            Dict[str, List[RowValue]]: The filters chosen, those of the selection over them.
        """
        chosen = self.filter_bar.filters() if self.filter_bar is not None else {}
        return {**chosen, **self.fixed}

    def _on_page(self, generation: int, offset: int, page: Tuple[List[CuratedRowValues], bool, Optional[int]]) -> None:
        """Show a page just read (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            offset (int): The first row of the page.
            page (Tuple[List[CuratedRowValues], bool, Optional[int]]): Its rows, whether more follow, and the rows
                matching when counted.
        """
        if sip.isdeleted(self):
            return
        if generation != self.generation:
            self.logger.debug(
                "Outdated %s page of read %d dropped (latest %d).", self.table.value, generation, self.generation
            )
            return
        rows, more, total = page
        self.model.set_rows(rows)
        self.pager.show_page(offset, len(rows), more, total)
        self.status_label.setText("" if rows else "No row matches.")
        self._on_selection()
        self.logger.debug("%s page from row %d shown: %d rows.", self.table.value, offset, len(rows))

    def _on_error(self, error: StorageError) -> None:
        """Report a read or a write which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("The %s view closed before its error was shown: %s", self.table.value, error)
            return
        self.logger.error("The %s cannot be read or written: %s", self.table.value, error)
        self.status_label.setText(f"Cannot be read or written: {error}")

    def _read(self, offset: int) -> None:
        """Read a page in the storage thread.

        Args:
            offset (int): The first row of the page.
        """
        self.generation += 1
        if not self.active:
            self.logger.debug("No selection: the %s are not read.", self.table.value)
            return
        generation, table, filters = self.generation, self.table, self._filters()
        current = self.filter_bar.current() if self.filter_bar is not None else True
        size = self.pager.PAGE_SIZE
        self.status_label.setText("Reading\u2026")
        self.logger.debug("Reading the %s from row %d, filters %s.", table.value, offset, filters)
        self.loop.submit(
            lambda storage: self.edits.page(storage, table, filters, offset, size, current),
            lambda page: self._on_page(generation, offset, page),
            self._on_error,
        )

    def _on_filters(self) -> None:
        """Read the first page again once a filter changed."""
        self.logger.debug("Filters of the %s changed.", self.table.value)
        self.pager.reset()
        self._read(0)

    def _on_written(self, message: str) -> None:
        """Report a change made by hand, and read the page again (GUI thread).

        Args:
            message (str): What was written.
        """
        if sip.isdeleted(self):
            self.logger.debug("The %s view closed before its change was shown: %s", self.table.value, message)
            return
        self.logger.info("Change of the %s written: %s", self.table.value, message)
        self.status_label.setText(message)
        self._read(self.pager.offset)
        self.edited.emit(message)

    def _write(self, values: CuratedRowValues, original: Optional[CuratedRowValues]) -> None:
        """Write a row typed by hand in the storage thread.

        Args:
            values (CuratedRowValues): The row typed.
            original (Optional[CuratedRowValues]): The row changed, `None` for a new row.
        """
        table = self.table
        self.status_label.setText("Writing\u2026")
        self.logger.debug("Writing a %s row typed by hand.", table.value)
        self.loop.submit(
            lambda storage: self.edits.save(storage, table, values, original), self._on_written, self._on_error
        )

    def _connect(self) -> None:
        """Bind the filters, the pager, the selection and the buttons."""
        if self.filter_bar is not None:
            self.filter_bar.changed.connect(self._on_filters)
        self.pager.moved.connect(self._read)
        selection = self.view.selectionModel()
        if selection is not None:
            selection.selectionChanged.connect(self._on_selection)
        else:
            self.logger.warning("The %s table has no selection model.", self.table.value)
        self.view.doubleClicked.connect(self.edit)
        self.new_button.clicked.connect(self.add_row)
        self.edit_button.clicked.connect(self.edit)
        self.delete_button.clicked.connect(self.delete)

    ############################
    # Publicly Exposed Methods #
    ############################

    def reload(self) -> None:
        """Read the page shown again."""
        self.logger.debug("Reloading the %s from row %d.", self.table.value, self.pager.offset)
        self._read(self.pager.offset)

    def set_fixed(self, fixed: Dict[str, List[RowValue]], defaults: Optional[CuratedRowValues] = None) -> None:
        """Show the rows of a selection, from the first page.

        Args:
            fixed (Dict[str, List[RowValue]]): The filters of the selection, e.g. its product.
            defaults (Optional[CuratedRowValues]): The values a new row of the selection starts from.
        """
        self.fixed = dict(fixed)
        self.defaults = dict(defaults or {})
        self.active = True
        self.logger.info("The %s show the selection %s.", self.table.value, self.fixed)
        self.pager.reset()
        self._read(0)
        self._update_buttons()

    def clear(self, message: str) -> None:
        """Show nothing until a selection is made (a late answer of the former one is dropped).

        Args:
            message (str): Why nothing is shown.
        """
        self.generation += 1
        self.active = False
        self.fixed, self.defaults = {}, {}
        self.model.set_rows([])
        self.pager.show_page(0, 0, False, None)
        self.status_label.setText(message)
        self._on_selection()
        self.logger.debug("The %s are cleared: %s", self.table.value, message)

    def set_choices(self, field: str, values: Sequence[str]) -> None:
        """Offer values in the list of a filtered column (e.g. the regions of the selected service).

        Args:
            field (str): The column.
            values (Sequence[str]): The values.
        """
        if self.filter_bar is None:
            self.logger.warning("The %s have no filter to offer values in.", self.table.value)
            return
        self.filter_bar.set_choices(field, values)

    def selected_row(self) -> Optional[CuratedRowValues]:
        """Get the selected row.

        Returns:
            Optional[CuratedRowValues]: The row, as dumped, `None` without selection.
        """
        return self._selected()

    def add_row(self) -> None:
        """Create a row from a form, starting from the values of the selection."""
        if not self.active:
            self.logger.warning("No selection: no %s row can be created.", self.table.value)
            return
        title = self.layouts.TITLES[self.table]
        dialog = self.EDITOR(
            f"New row: {title}",
            self.layouts.MODELS[self.table],
            self.layouts.template(self.table, self.defaults),
            self.logger,
            self.layouts.HIDDEN[self.table],
            self.layouts.JSON_FIELDS[self.table],
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_values is None:
            self.logger.debug("New %s row cancelled.", self.table.value)
            return
        self._write(dialog.result_values, None)

    def edit(self) -> None:
        """Change the selected row from a form."""
        row = self._selected()
        if row is None:
            self.logger.warning("No %s row selected to edit.", self.table.value)
            self.status_label.setText("Select a row to edit.")
            return
        dialog = self.EDITOR(
            f"Edit: {self.layouts.describe(self.table, row)}",
            self.layouts.MODELS[self.table],
            row,
            self.logger,
            self.layouts.HIDDEN[self.table],
            self.layouts.JSON_FIELDS[self.table],
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_values is None:
            self.logger.debug("Edit of the %s row cancelled.", self.table.value)
            return
        self._write(dialog.result_values, row)

    def delete(self) -> None:
        """Delete the selected row, once confirmed: a current crawled price or free tier is closed instead."""
        row = self._selected()
        if row is None:
            self.logger.warning("No %s row selected to delete.", self.table.value)
            self.status_label.setText("Select a row to delete.")
            return
        name = self.layouts.describe(self.table, row)
        if self.layouts.is_crawled(self.table, row) and self.layouts.is_current(self.table, row):
            question = f"Close {name}? It was written by a crawl: it stays in the history, no longer current."
        else:
            question = f"Delete {name}? It is removed for good."
        answer = QMessageBox.question(self, "Delete the row", question)
        if answer != QMessageBox.StandardButton.Yes:
            self.logger.debug("Deletion of the %s row %s cancelled.", self.table.value, name)
            return
        table = self.table
        self.status_label.setText("Writing\u2026")
        self.logger.info("Deleting the %s row %s.", table.value, name)
        self.loop.submit(lambda storage: self.edits.remove(storage, table, row), self._on_written, self._on_error)
