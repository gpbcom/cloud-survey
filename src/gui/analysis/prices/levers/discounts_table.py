from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
from pydantic import ValidationError
from PyQt6.QtWidgets import QCheckBox, QComboBox, QDoubleSpinBox, QTableWidget, QTableWidgetItem

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.finops.provider_discount import ProviderDiscount


class DiscountsTable(QTableWidget):
    """The discounts negotiated with the providers (lever `negotiated`), editable: off until a person enables one.

    Attributes:
        HEADERS (ClassVar[List[str]]): The column titles.
        logger (Logger): The table logger.

    Notes:
        - Such discounts are not public: the results flag every cost they lower as "negotiated, not public".
        - One discount per provider at most (the save refuses a provider named twice).
    """

    HEADERS: ClassVar[List[str]] = ["Provider", "Discount (%)", "Applied", "Note (agreement, date)"]

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Build the table, empty.

        Args:
            logger (Optional[Logger]): The table logger.
        """
        super().__init__(0, len(self.HEADERS))
        self.logger = logger if logger else getLogger(__name__)
        self.setHorizontalHeaderLabels(self.HEADERS)
        header = self.horizontalHeader()
        if header is not None:
            header.setStretchLastSection(True)
        self.setToolTip(
            "A discount off a provider's list prices (an enterprise discount programme, a Microsoft Azure consumption "
            "commitment, a private price): not public, set by hand, applied when ticked."
        )
        self.logger.debug("Negotiated discounts table built.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def add_discount(self, discount: Optional[ProviderDiscount] = None) -> None:
        """Add a discount at the end (a new one: AWS, 0 %, not applied).

        Args:
            discount (Optional[ProviderDiscount]): The discount, a new one when `None`.
        """
        shown = discount or ProviderDiscount(provider=CloudProvider.AWS)
        row = self.rowCount()
        self.insertRow(row)
        provider = QComboBox()
        for member in CloudProvider:
            provider.addItem(member.value, member.value)
        provider.setCurrentIndex(max(provider.findData(shown.provider.value), 0))
        percent = QDoubleSpinBox()
        percent.setRange(0, 90)
        percent.setDecimals(2)
        percent.setSuffix(" %")
        percent.setValue(shown.percent)
        enabled = QCheckBox()
        enabled.setChecked(shown.enabled)
        self.setCellWidget(row, 0, provider)
        self.setCellWidget(row, 1, percent)
        self.setCellWidget(row, 2, enabled)
        self.setItem(row, 3, QTableWidgetItem(shown.note))

    def set_discounts(self, discounts: Sequence[ProviderDiscount]) -> None:
        """Show discounts.

        Args:
            discounts (Sequence[ProviderDiscount]): The discounts.
        """
        self.setRowCount(0)
        for discount in discounts:
            self.add_discount(discount)
        self.logger.debug("%d negotiated discounts shown.", len(discounts))

    def remove_selected(self) -> int:
        """Remove the discounts selected.

        Returns:
            int: The discounts removed.
        """
        rows = sorted({index.row() for index in self.selectedIndexes()}, reverse=True)
        for row in rows:
            self.removeRow(row)
        self.logger.info("%d negotiated discounts removed.", len(rows))
        return len(rows)

    def discounts(self) -> List[ProviderDiscount]:
        """Read the discounts shown.

        Returns:
            List[ProviderDiscount]: The discounts, in order.

        Raises:
            ValidationError: If a discount is invalid.
        """
        discounts: List[ProviderDiscount] = []
        for row in range(self.rowCount()):
            provider, percent, enabled, note = (
                self.cellWidget(row, 0),
                self.cellWidget(row, 1),
                self.cellWidget(row, 2),
                self.item(row, 3),
            )
            try:
                discounts.append(
                    ProviderDiscount.model_validate(
                        {
                            "provider": provider.currentData() if isinstance(provider, QComboBox) else None,
                            "percent": percent.value() if isinstance(percent, QDoubleSpinBox) else 0.0,
                            "enabled": enabled.isChecked() if isinstance(enabled, QCheckBox) else False,
                            "note": note.text().strip() if note else "",
                        }
                    )
                )
            except ValidationError as e:
                self.logger.warning("The negotiated discount of row %d is invalid: %s", row + 1, e.errors()[0]["msg"])
                raise
        return discounts
