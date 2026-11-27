from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem

# First Party Imports.
from models.cloud.enums import UsageDriver
from models.cloud.prices.profiles.item_usage import ItemUsage
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile


class ItemUsageTable(QTableWidget):
    """The items of a use-case profile and what drives each one's billed quantity, editable.

    Attributes:
        HEADERS (ClassVar[List[str]]): The column titles.
        DRIVERS (ClassVar[Dict[UsageDriver, str]]): The label of each driver.
        UNSET (ClassVar[float]): The value of a count or rate taken from the assumptions (shown `from assumptions`).
        changed (pyqtSignal): Emitted when an item's driver, count or rate changes.
        profile (Optional[UsageProfile]): The profile shown.
        own (Dict[int, Optional[UsageAssumptions]]): The item's own assumptions, by row.
        logger (Logger): The table logger.

    Notes:
        - Fixed: the quantity a month as written. Instances: the count of instances running. Users: the users (else
          those of the assumptions) times a rate a user a day (else the assumptions'). Storage: the GiB stored. Runs:
          the runs a month of a job.
        - The item's own assumptions are edited in the form under the table, for the row selected.
    """

    HEADERS: ClassVar[List[str]] = ["Item", "Unit", "Fixed quantity", "Driver", "Count", "Rate / user / day"]
    DRIVERS: ClassVar[Dict[UsageDriver, str]] = {
        UsageDriver.FIXED: "Fixed quantity",
        UsageDriver.INSTANCES: "Instances running",
        UsageDriver.USERS: "Users × rate",
        UsageDriver.STORAGE: "Data stored (grows)",
        UsageDriver.RUNS: "Runs of a job",
    }
    UNSET: ClassVar[float] = -1.0

    changed = pyqtSignal()

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Build the table, empty.

        Args:
            logger (Optional[Logger]): The table logger.
        """
        super().__init__(0, len(self.HEADERS))
        self.logger = logger if logger else getLogger(__name__)
        self.profile: Optional[UsageProfile] = None
        self.own: Dict[int, Optional[UsageAssumptions]] = {}
        self.setHorizontalHeaderLabels(self.HEADERS)
        self.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        header = self.horizontalHeader()
        if header is not None:
            header.setStretchLastSection(True)
        self.logger.debug("Item usage table built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _number(self, value: Optional[Decimal], unset: str) -> QDoubleSpinBox:
        """Build a box of a count or a rate, its lowest value standing for the assumptions'.

        Args:
            value (Optional[Decimal]): The value, `None` for the assumptions'.
            unset (str): What the lowest value says.

        Returns:
            QDoubleSpinBox: The box.
        """
        box = QDoubleSpinBox()
        box.setRange(self.UNSET, 1e12)
        box.setDecimals(3)
        box.setSpecialValueText(unset)
        box.setValue(float(value) if value is not None else self.UNSET)
        box.valueChanged.connect(self.changed)
        return box

    def _value(self, row: int, column: int) -> Optional[Decimal]:
        """Read a count or a rate.

        Args:
            row (int): The row.
            column (int): The column.

        Returns:
            Optional[Decimal]: The value, `None` for the assumptions'.
        """
        box = self.cellWidget(row, column)
        if not isinstance(box, QDoubleSpinBox) or box.value() <= self.UNSET:
            return None
        return Decimal(str(box.value()))

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_profile(self, profile: Optional[UsageProfile]) -> None:
        """Show the items of a profile.

        Args:
            profile (Optional[UsageProfile]): The profile, `None` for none.
        """
        self.profile = profile
        self.own = {}
        if profile is not None and not profile.items:
            self.logger.warning("The profile %s has no item: no driver to set.", profile.name)
        self.setRowCount(0)
        for row, item in enumerate(profile.items if profile else []):
            self.insertRow(row)
            usage = item.usage or ItemUsage()
            for column, text in enumerate((item.label, item.unit.value, f"{item.quantity:g}")):
                cell = QTableWidgetItem(text)
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.setItem(row, column, cell)
            driver = QComboBox()
            for member, label in self.DRIVERS.items():
                driver.addItem(label, member.value)
            driver.setCurrentIndex(max(driver.findData(usage.driver.value), 0))
            driver.currentIndexChanged.connect(self.changed)
            self.setCellWidget(row, 3, driver)
            self.setCellWidget(row, 4, self._number(usage.count, "from assumptions / 1"))
            self.setCellWidget(row, 5, self._number(usage.rate, "from assumptions"))
            self.own[row] = usage.assumptions
        self.logger.debug("Items of %s shown: %d.", profile.name if profile else "no profile", self.rowCount())

    def set_own(self, row: int, assumptions: Optional[UsageAssumptions]) -> None:
        """Set an item's own assumptions.

        Args:
            row (int): The item's row.
            assumptions (Optional[UsageAssumptions]): Its assumptions, `None` (or none set) for its profile's.
        """
        self.own[row] = assumptions if assumptions and assumptions.set_names() else None

    def usage_items(self) -> List[UsageItem]:
        """Read the items with their drivers.

        Returns:
            List[UsageItem]: The items of the profile, a fixed item without own assumptions keeping no usage.
        """
        if self.profile is None:
            return []
        items: List[UsageItem] = []
        for row, item in enumerate(self.profile.items):
            box = self.cellWidget(row, 3)
            driver = UsageDriver(str(box.currentData())) if isinstance(box, QComboBox) else UsageDriver.FIXED
            count, rate, own = self._value(row, 4), self._value(row, 5), self.own.get(row)
            plain = driver == UsageDriver.FIXED and count is None and rate is None and own is None
            usage = None if plain else ItemUsage(driver=driver, count=count, rate=rate, assumptions=own)
            items.append(item.model_copy(update={"usage": usage}))
        return items
