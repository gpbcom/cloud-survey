from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTabWidget, QVBoxLayout

# First Party Imports.
from gui.prices.rows.price_layouts import PriceLayouts
from gui.prices.rows.price_table_view import PriceTableView
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.storage.enums import StorageTable


class PricesManager(QDialog):
    """The window editing the price tables: prices, free tiers, usage profiles, price sources and quotes.

    Attributes:
        MINIMUM_SIZE (ClassVar[Tuple[int, int]]): The smallest size of the window, in pixels.
        edited (pyqtSignal): Emitted with what was written, once a change made by hand is written.
        tabs (QTabWidget): A tab per table.
        views (Dict[StorageTable, PriceTableView]): The table of each tab.
        status_label (QLabel): What happened last.
        logger (Logger): The manager logger.

    Notes:
        - The window is not modal: the views stay usable while it is open.
        - Each table is read a page at a time (200 rows), filtered by provider, service, region, unit, model and
          origin where it has them: millions of prices are never read at once.
        - A row is created, changed or deleted in the form of its model (the Catalogues manager's). A price or a
          free tier changed by hand is revised: its former row is closed and kept in the history, the new one is
          written as changed by a person (bold) and no crawl replaces it. Deleting a crawled one closes it, once
          confirmed, deleting one made by hand removes it. The cached workload costs a change may enter are
          cleared.
    """

    MINIMUM_SIZE: ClassVar[Tuple[int, int]] = (1200, 680)

    edited = pyqtSignal(str)

    def __init__(self, theme: Theme, loop: StorageLoop, logger: Optional[Logger] = None) -> None:
        """Build the window, read when shown.

        Args:
            theme (Theme): The application theme.
            loop (StorageLoop): The storage thread of the GUI.
            logger (Optional[Logger]): The manager logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.setWindowTitle("Prices manager")
        self.setMinimumSize(*self.MINIMUM_SIZE)
        self.tabs = QTabWidget()
        self.views: Dict[StorageTable, PriceTableView] = {}
        self.status_label = QLabel(
            "Changes are written to the database at once: "   # noqa: E501
            "a price changed by hand is never replaced by a crawl."
        )
        self.status_label.setObjectName("muted")
        self.status_label.setWordWrap(True)
        for table in PriceLayouts.TABLES:
            view = PriceTableView(theme, loop, table, PriceLayouts.FILTERS[table])
            view.edited.connect(self._on_edited)
            self.views[table] = view
            self.tabs.addTab(view, PriceLayouts.TITLES[table])
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        footer = QHBoxLayout()
        footer.addWidget(self.status_label, 1)
        footer.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addLayout(footer)
        self.logger.debug("Prices manager built (%d tables).", len(self.views))

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_edited(self, message: str) -> None:
        """Report a change made by hand.

        Args:
            message (str): What was written.
        """
        self.logger.info("Prices manager change: %s", message)
        self.status_label.setText(message)
        self.edited.emit(message)

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self) -> None:
        """Read the first page of every table."""
        self.logger.debug("Reading the price tables for the manager.")
        for view in self.views.values():
            view.reload()

    def open_on(self, table: StorageTable = StorageTable.SERVICE_PRICES) -> None:
        """Show the window on a table, reading them.

        Args:
            table (StorageTable): The table shown.
        """
        if table not in self.views:
            self.logger.warning("The table %s is not a price table: the prices are shown.", table.value)
            table = StorageTable.SERVICE_PRICES
        self.logger.info("Prices manager opened on the %s.", table.value)
        self.tabs.setCurrentWidget(self.views[table])
        self.load()
        self.show()
        self.raise_()
        self.activateWindow()
