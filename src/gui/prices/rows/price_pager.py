from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Optional

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QToolButton, QWidget


class PricePager(QWidget):
    """Moves a price table a page at a time: the previous and next pages, and which rows are shown.

    Attributes:
        PAGE_SIZE (ClassVar[int]): The rows of a page.
        moved (pyqtSignal): Emitted with the first row of the page asked for.
        offset (int): The first row of the page shown.
        more (bool): Whether rows follow the page shown.
        previous_button, next_button (QToolButton): Move a page back or forward.
        label (QLabel): The rows shown, of how many when they are counted.
        logger (Logger): The pager logger.

    Notes:
        A page is read with one row more than it shows: whether a next page exists is known without counting the
        rows (a count over millions of prices is slow), the prices of a first page only being counted.
    """

    PAGE_SIZE: ClassVar[int] = 200

    moved = pyqtSignal(int)

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Build the pager, on the first page.

        Args:
            logger (Optional[Logger]): The pager logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.offset = 0
        self.more = False
        self.previous_button = QToolButton()
        self.previous_button.setObjectName("chartTool")
        self.previous_button.setText("\u2039 Previous")
        self.previous_button.setToolTip(f"The previous {self.PAGE_SIZE} rows")
        self.next_button = QToolButton()
        self.next_button.setObjectName("chartTool")
        self.next_button.setText("Next \u203a")
        self.next_button.setToolTip(f"The next {self.PAGE_SIZE} rows")
        self.label = QLabel()
        self.label.setObjectName("muted")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.previous_button)
        layout.addWidget(self.label, 1)
        layout.addWidget(self.next_button)
        self.previous_button.clicked.connect(self.previous)
        self.next_button.clicked.connect(self.next)
        self.show_page(0, 0, False, None)
        self.logger.debug("Price pager built: %d rows a page.", self.PAGE_SIZE)

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_page(self, offset: int, shown: int, more: bool, total: Optional[int]) -> None:
        """Show which rows the table shows.

        Args:
            offset (int): The first row of the page.
            shown (int): The rows of the page.
            more (bool): Whether rows follow.
            total (Optional[int]): The rows matching, `None` when they are not counted.
        """
        self.offset, self.more = offset, more
        if not shown:
            text = "No row"
        else:
            text = f"Rows {offset + 1:,}\u2013{offset + shown:,}"
            text += f" of {total:,}" if total is not None else (" (more follow)" if more else "")
        self.label.setText(text)
        self.previous_button.setEnabled(offset > 0)
        self.next_button.setEnabled(more)
        self.logger.debug("Price pager on rows %d to %d (more: %s).", offset, offset + shown, more)

    def reset(self) -> None:
        """Go back to the first page, without telling (the table is read again from its start)."""
        self.offset = 0
        self.logger.debug("Price pager back on the first page.")

    def previous(self) -> None:
        """Ask for the previous page."""
        if self.offset <= 0:
            self.logger.warning("Already on the first price page.")
            return
        self.logger.info("Previous price page asked for, from row %d.", self.offset)
        self.moved.emit(max(self.offset - self.PAGE_SIZE, 0))

    def next(self) -> None:
        """Ask for the next page."""
        if not self.more:
            self.logger.warning("No price page after the row %d.", self.offset)
            return
        self.logger.info("Next price page asked for, from row %d.", self.offset)
        self.moved.emit(self.offset + self.PAGE_SIZE)
