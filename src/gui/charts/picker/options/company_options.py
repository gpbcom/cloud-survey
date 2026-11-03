from __future__ import annotations

# Standard Library Imports.
import html
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Set, Tuple

# Third Party Imports.
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

# First Party Imports.
from gui.widgets.compact_combo import CompactCombo
from models.companies.enums import FinancialControl, FinancialGranularity
from models.companies.help.financials_help import FinancialsHelp

type CompanyChoice = Tuple[str, str, str]


class CompanyOptions(QWidget):
    """The options of the company metrics of a chart: the companies drawn, their period and their currency.

    Attributes:
        PERIODS (ClassVar[Tuple[Tuple[str, FinancialGranularity], ...]]): The period choices.
        CURRENCIES (ClassVar[Tuple[Tuple[str, str], ...]]): The currency choices: their name and value.
        OWN (ClassVar[str]): The value of the company's own currency.
        changed (pyqtSignal): Emitted after each change by the user.
        helps (FinancialsHelp): The explanations of the options.
        companies_button (QToolButton): The companies drawn per company, by region of headquarters (a checkable menu).
        period_box (CompactCombo): Fiscal years, quarters or trailing twelve months.
        currency_box (CompactCombo): The company's own currency or US dollars.
        picked (Set[str]): The companies checked.
        logger (Logger): The options logger.

    Notes:
        - The companies are picked for a chart per company only: a chart per provider draws the parent company of
          each provider.
        - The options are shown with a company metric only (`set_state`).
    """

    PERIODS: ClassVar[Tuple[Tuple[str, FinancialGranularity], ...]] = (
        ("Fiscal years", FinancialGranularity.YEAR),
        ("Quarters", FinancialGranularity.QUARTER),
        ("Trailing 12 months", FinancialGranularity.TTM),
    )
    CURRENCIES: ClassVar[Tuple[Tuple[str, str], ...]] = (("Own currency", "own"), ("US dollar", "USD"))
    OWN: ClassVar[str] = "own"

    changed = pyqtSignal()

    def __init__(
        self, helps: FinancialsHelp, companies: Sequence[CompanyChoice], logger: Optional[Logger] = None
    ) -> None:
        """Build the options, none picked.

        Args:
            helps (FinancialsHelp): The explanations of the options.
            companies (Sequence[CompanyChoice]): The key, name and region of every company offered.
            logger (Optional[Logger]): The options logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.helps = helps
        self.picked: Set[str] = set()
        self.companies_button = QToolButton()
        self.companies_button.setObjectName("optionChecklist")
        self.companies_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.companies_button.setMenu(QMenu(self.companies_button))
        self.companies_button.setAccessibleName("Companies")
        self.period_box = CompactCombo(16)
        for name, granularity in self.PERIODS:
            self.period_box.addItem(name, granularity.value)
        self.currency_box = CompactCombo(12)
        for name, currency in self.CURRENCIES:
            self.currency_box.addItem(name, currency)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for widget in (self.companies_button, self.period_box, self.currency_box):
            layout.addWidget(widget)
        self._fill_companies(companies)
        self._explain()
        self.period_box.currentIndexChanged.connect(lambda index: self.changed.emit())
        self.currency_box.currentIndexChanged.connect(lambda index: self.changed.emit())
        self.logger.debug("Company options built: %d companies offered.", len(companies))

    ############################
    # Internal Helpers Methods #
    ############################

    def _tooltip(self, control: FinancialControl) -> str:
        """Write the tooltip of an option.

        Args:
            control (FinancialControl): The option.

        Returns:
            str: Its title and what it changes, empty when it has no help.
        """
        found = self.helps.control(control)
        return f"<qt><b>{html.escape(found.title)}</b><br>{html.escape(found.summary)}</qt>" if found else ""

    def _caption(self) -> None:
        """Print the number of companies picked on their button."""
        self.companies_button.setText(f"Companies ({len(self.picked)}) ▾")

    def _fill_companies(self, companies: Sequence[CompanyChoice]) -> None:
        """List the companies in their menu, by region of headquarters.

        Args:
            companies (Sequence[CompanyChoice]): The key, name and region of every company offered.
        """
        menu = self.companies_button.menu()
        if menu is None:
            self.logger.error("The companies button has no menu: no company offered.")
            return
        by_region: Dict[str, List[Tuple[str, str]]] = {}
        for key, label, region in companies:
            by_region.setdefault(region, []).append((label, key))
        for region in sorted(by_region):
            menu.addSection(region)
            for label, key in sorted(by_region[region]):
                action = QAction(label, menu)
                action.setCheckable(True)
                action.setData(key)
                menu.addAction(action)
        menu.triggered.connect(self._on_company)

    def _explain(self) -> None:
        """Write the tooltip of every option."""
        for widget, control in (
            (self.companies_button, FinancialControl.COMPANIES),
            (self.period_box, FinancialControl.PERIOD),
            (self.currency_box, FinancialControl.CURRENCY),
        ):
            widget.setToolTip(self._tooltip(control))
        self._caption()

    def _on_company(self, action: QAction) -> None:
        """Pick or drop a company, and report the change.

        Args:
            action (QAction): Its menu entry.
        """
        key = str(action.data())
        if action.isChecked():
            self.picked.add(key)
        elif len(self.picked) > 1:
            self.picked.discard(key)
        else:
            self.logger.warning("The last company drawn cannot be dropped.")
            action.setChecked(True)
            return
        self._caption()
        self.logger.info("Companies drawn: %s.", ", ".join(sorted(self.picked)))
        self.changed.emit()

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_state(
        self, companies: Sequence[str], granularity: FinancialGranularity, in_usd: bool, per_company: bool
    ) -> None:
        """Show the options of a chart, without emitting a change.

        Args:
            companies (Sequence[str]): The companies drawn per company.
            granularity (FinancialGranularity): The period of the company metrics.
            in_usd (bool): Whether the amounts are in US dollars.
            per_company (bool): Whether the chart is drawn per company (the companies are picked).
        """
        self.blockSignals(True)
        self.period_box.blockSignals(True)
        self.currency_box.blockSignals(True)
        menu = self.companies_button.menu()
        actions = [action for action in (menu.actions() if menu else []) if action.isCheckable()]
        offered = {str(action.data()) for action in actions}
        self.picked = {key for key in companies if key in offered}
        missing = [key for key in companies if key not in offered]
        if missing:
            self.logger.warning("Companies not offered, left out: %s.", ", ".join(missing))
        for action in actions:
            action.setChecked(str(action.data()) in self.picked)
        self.period_box.setCurrentIndex(max(self.period_box.findData(granularity.value), 0))
        self.currency_box.setCurrentIndex(1 if in_usd else 0)
        self.companies_button.setVisible(per_company)
        self._caption()
        self.period_box.blockSignals(False)
        self.currency_box.blockSignals(False)
        self.blockSignals(False)
        self.logger.debug(
            "Company options shown: %d companies, %s, US dollars %s.", len(self.picked), granularity, in_usd
        )

    def companies(self) -> List[str]:
        """Get the companies picked.

        Returns:
            List[str]: Their keys, sorted.
        """
        return sorted(self.picked)

    def period(self) -> FinancialGranularity:
        """Get the period picked.

        Returns:
            FinancialGranularity: A fiscal year, a quarter or the trailing twelve months.
        """
        return FinancialGranularity(str(self.period_box.currentData()))

    def in_usd(self) -> bool:
        """Tell whether the amounts are drawn in US dollars.

        Returns:
            bool: Whether they are (else in each company's own currency).
        """
        return str(self.currency_box.currentData()) != self.OWN

    def pick(self, key: str) -> None:
        """Pick or drop a company as its menu entry does.

        Args:
            key (str): The company key.
        """
        menu = self.companies_button.menu()
        action = next(
            (one for one in (menu.actions() if menu else []) if one.isCheckable() and str(one.data()) == key), None
        )
        if action is None:
            self.logger.warning("The company %s is not offered.", key)
            return
        action.setChecked(not action.isChecked())
        self._on_company(action)
