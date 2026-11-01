from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

# First Party Imports.
from analytics.prices.insights.unit_price_comparer import UnitPriceComparer
from gui.correspondence.prices.concept.result_table import ResultTable
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.prices.analysis.unit_price import UnitPrice
from storage.exception import StorageError


class UnitPriceView(QWidget):
    """The unit prices of the equivalent services of a concept, side by side: the cheapest and the median.

    Attributes:
        COLUMNS (ClassVar[List[Tuple[str, str]]]): The header and the field of each column.
        CURRENCY (ClassVar[str]): The currency the prices are compared in.
        loop (StorageLoop): The storage thread of the GUI.
        generation (int): The number of reads asked for, so that only the latest one is shown.
        caption (QLabel): What the table shows, or why it is empty.
        table (ResultTable): One line per service and unit.
        logger (Logger): The view logger.

    Notes:
        The prices of each service are brought to their normalized unit (per hour, per GiB-month and so on) and
        converted to one currency (`UnitPriceComparer`), so that the services of a unit compare directly.
    """

    COLUMNS: ClassVar[List[Tuple[str, str]]] = [
        ("Provider", "provider"),
        ("Service", "product"),
        ("Unit", "unit"),
        ("Cheapest", "cheapest"),
        ("Median", "median"),
        ("Currency", "currency"),
        ("Prices", "prices"),
        ("Cheapest in", "region"),
    ]
    CURRENCY: ClassVar[str] = "USD"

    def __init__(self, loop: StorageLoop, logger: Optional[Logger] = None) -> None:
        """Build an empty view.

        Args:
            loop (StorageLoop): The storage thread of the GUI.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.loop = loop
        self.generation = 0
        self.caption = QLabel()
        self.caption.setObjectName("muted")
        self.caption.setWordWrap(True)
        self.table = ResultTable(self.COLUMNS, self.logger)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.caption)
        layout.addWidget(self.table, 1)
        self.clear("Select a concept row of the diagram to compare the unit prices of its services.")
        self.logger.debug("Unit price view built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_prices(self, generation: int, name: str, prices: List[UnitPrice]) -> None:
        """Show the unit prices of a concept (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            name (str): The concept.
            prices (List[UnitPrice]): One per service and unit.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Outdated unit prices of read %d dropped.", generation)
            return
        self.table.set_rows([price.model_dump(mode="json") for price in prices])
        if not prices:
            self.logger.warning("No service of the concept %s has a price to compare.", name)
            self.caption.setText(f"{name}: no service has a price to compare yet (run Prices > Crawl prices).")
            return
        units = len({price.unit for price in prices})
        self.caption.setText(
            f"{name}: {len(prices)} services priced over {units} unit{'s' if units != 1 else ''}, in "
            f"{self.CURRENCY}, cheapest first within each unit."
        )
        self.logger.info("Unit prices of %s shown: %d lines over %d units.", name, len(prices), units)

    def _on_error(self, error: StorageError) -> None:
        """Report a read which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Unit price view closed before its error was shown: %s", error)
            return
        self.logger.error("The unit prices cannot be read: %s", error)
        self.caption.setText(f"The unit prices cannot be read: {error}")

    ############################
    # Publicly Exposed Methods #
    ############################

    def clear(self, message: str) -> None:
        """Show nothing (a late answer of the former selection is dropped).

        Args:
            message (str): Why.
        """
        self.generation += 1
        self.table.set_rows([])
        self.caption.setText(message)
        self.logger.debug("Unit prices cleared: %s", message)

    def show_concept(self, concept_id: int, name: str) -> None:
        """Compare the unit prices of the services of a concept.

        Args:
            concept_id (int): The concept.
            name (str): Its name, for the caption.
        """
        self.generation += 1
        generation, currency = self.generation, self.CURRENCY
        self.caption.setText(f"{name}: reading the unit prices\u2026")
        self.logger.debug("Comparing the unit prices of the concept %d.", concept_id)
        self.loop.submit(
            lambda storage: UnitPriceComparer(storage, self.logger).compare(concept_id, currency),
            lambda prices: self._on_prices(generation, name, prices),
            self._on_error,
        )
