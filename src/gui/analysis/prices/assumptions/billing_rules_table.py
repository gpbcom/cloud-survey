from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
from pydantic import ValidationError
from PyQt6.QtWidgets import QComboBox, QSpinBox, QTableWidget, QTableWidgetItem

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.assumptions.billing_rule import BillingRule


class BillingRulesTable(QTableWidget):
    """The billing rules of the providers: the increment a run is rounded up to and the least billed, editable.

    Attributes:
        HEADERS (ClassVar[List[str]]): The column titles.
        ANY (ClassVar[str]): The provider entry of a rule of every provider.
        logger (Logger): The table logger.

    Notes:
        The first rule matching an item at a provider wins: order matters (a provider's specific rules first, a rule
        of every provider last).
    """

    HEADERS: ClassVar[List[str]] = ["Provider", "Applies to (pattern)", "Increment (s)", "Minimum (s)", "Note"]
    ANY: ClassVar[str] = "Any provider"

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
            "Per second: increment 1. Per minute: 60. Per hour started: 3600. The minimum is the least time billed "
            "per run. The pattern (a regular expression, its case ignored) matches the item's concept, family, "
            "system and label; empty, every item of the provider."
        )
        self.logger.debug("Billing rules table built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _seconds(self, value: int, low: int) -> QSpinBox:
        """Build a box of seconds.

        Args:
            value (int): Its value.
            low (int): Its least value.

        Returns:
            QSpinBox: The box.
        """
        box = QSpinBox()
        box.setRange(low, 86_400)
        box.setValue(value)
        return box

    ############################
    # Publicly Exposed Methods #
    ############################

    def add_rule(self, rule: Optional[BillingRule] = None) -> None:
        """Add a rule at the end (a new rule bills per second without minimum).

        Args:
            rule (Optional[BillingRule]): The rule, a new one when `None`.
        """
        shown = rule or BillingRule()
        row = self.rowCount()
        self.insertRow(row)
        provider = QComboBox()
        provider.addItem(self.ANY, "")
        for member in CloudProvider:
            provider.addItem(member.value, member.value)
        provider.setCurrentIndex(max(provider.findData(shown.provider.value if shown.provider else ""), 0))
        self.setCellWidget(row, 0, provider)
        self.setItem(row, 1, QTableWidgetItem(shown.pattern or ""))
        self.setCellWidget(row, 2, self._seconds(shown.increment_s, 1))
        self.setCellWidget(row, 3, self._seconds(shown.minimum_s, 0))
        self.setItem(row, 4, QTableWidgetItem(shown.note))

    def set_rules(self, rules: Sequence[BillingRule]) -> None:
        """Show rules, in order.

        Args:
            rules (Sequence[BillingRule]): The rules.
        """
        self.setRowCount(0)
        for rule in rules:
            self.add_rule(rule)
        self.logger.debug("%d billing rules shown.", len(rules))

    def remove_selected(self) -> int:
        """Remove the rules selected.

        Returns:
            int: The rules removed.
        """
        rows = sorted({index.row() for index in self.selectedIndexes()}, reverse=True)
        for row in rows:
            self.removeRow(row)
        self.logger.info("%d billing rules removed.", len(rows))
        return len(rows)

    def rules(self) -> List[BillingRule]:
        """Read the rules shown.

        Returns:
            List[BillingRule]: The rules, in order.

        Raises:
            ValidationError: If a rule is invalid (its pattern is no regular expression).
        """
        rules: List[BillingRule] = []
        for row in range(self.rowCount()):
            provider, increment, minimum = self.cellWidget(row, 0), self.cellWidget(row, 2), self.cellWidget(row, 3)
            pattern, note = self.item(row, 1), self.item(row, 4)
            try:
                rules.append(
                    BillingRule.model_validate(
                        {
                            "provider": (provider.currentData() or None) if isinstance(provider, QComboBox) else None,
                            "pattern": (pattern.text().strip() or None) if pattern else None,
                            "increment_s": increment.value() if isinstance(increment, QSpinBox) else 1,
                            "minimum_s": minimum.value() if isinstance(minimum, QSpinBox) else 0,
                            "note": note.text().strip() if note else "",
                        }
                    )
                )
            except ValidationError as e:
                self.logger.warning("The billing rule of row %d is invalid: %s", row + 1, e.errors()[0]["msg"])
                raise
        return rules
