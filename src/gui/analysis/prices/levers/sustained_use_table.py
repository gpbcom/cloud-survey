from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# Third Party Imports.
from pydantic import ValidationError
from PyQt6.QtWidgets import QComboBox, QTableWidget, QTableWidgetItem

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.finops.sustained_use_rule import SustainedUseRule


class SustainedUseTable(QTableWidget):
    """The providers' automatic discounts for the machines running most of the month (lever `sustained-use`).

    Attributes:
        HEADERS (ClassVar[List[str]]): The column titles.
        logger (Logger): The table logger.

    Notes:
        - The rates are the share of the list price billed in each equal slice of the month, separated by commas
          (`1, 0.8, 0.6, 0.4`: 30 % off a machine always on). The first rule matching an offer wins.
    """

    HEADERS: ClassVar[List[str]] = ["Provider", "Machines (pattern)", "Rates a slice of the month", "Source"]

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
            "The pattern (a regular expression, its case ignored) matches an offer's machine type, family or "
            "description. The rates are the share billed in each slice of the month, separated by commas."
        )
        self.logger.debug("Sustained-use rules table built.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def add_rule(self, rule: Optional[SustainedUseRule] = None) -> None:
        """Add a rule at the end (a new one: Google, every machine, no discount).

        Args:
            rule (Optional[SustainedUseRule]): The rule, a new one when `None`.
        """
        shown = rule or SustainedUseRule(provider=CloudProvider.GCP, pattern=".", rates=[1.0])
        row = self.rowCount()
        self.insertRow(row)
        provider = QComboBox()
        for member in CloudProvider:
            provider.addItem(member.value, member.value)
        provider.setCurrentIndex(max(provider.findData(shown.provider.value), 0))
        self.setCellWidget(row, 0, provider)
        self.setItem(row, 1, QTableWidgetItem(shown.pattern))
        self.setItem(row, 2, QTableWidgetItem(", ".join(f"{rate:g}" for rate in shown.rates)))
        self.setItem(row, 3, QTableWidgetItem(shown.source))

    def set_rules(self, rules: Sequence[SustainedUseRule]) -> None:
        """Show rules, in order.

        Args:
            rules (Sequence[SustainedUseRule]): The rules.
        """
        self.setRowCount(0)
        for rule in rules:
            self.add_rule(rule)
        self.logger.debug("%d sustained-use rules shown.", len(rules))

    def remove_selected(self) -> int:
        """Remove the rules selected.

        Returns:
            int: The rules removed.
        """
        rows = sorted({index.row() for index in self.selectedIndexes()}, reverse=True)
        for row in rows:
            self.removeRow(row)
        self.logger.info("%d sustained-use rules removed.", len(rows))
        return len(rows)

    def rules(self) -> List[SustainedUseRule]:
        """Read the rules shown.

        Returns:
            List[SustainedUseRule]: The rules, in order.

        Raises:
            ValidationError: If a rule is invalid (its pattern, its rates).
        """
        rules: List[SustainedUseRule] = []
        for row in range(self.rowCount()):
            provider, pattern, rates, source = (
                self.cellWidget(row, 0),
                self.item(row, 1),
                self.item(row, 2),
                self.item(row, 3),
            )
            texts = [part.strip() for part in (rates.text() if rates else "").split(",") if part.strip()]
            try:
                rules.append(
                    SustainedUseRule.model_validate(
                        {
                            "provider": provider.currentData() if isinstance(provider, QComboBox) else None,
                            "pattern": pattern.text().strip() if pattern else "",
                            "rates": texts,
                            "source": source.text().strip() if source else "",
                        }
                    )
                )
            except ValidationError as e:
                self.logger.warning("The sustained-use rule of row %d is invalid: %s", row + 1, e.errors()[0]["msg"])
                raise
        return rules
