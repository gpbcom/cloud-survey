from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6.QtCore import QDate, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from gui.analysis.evolution.prices.service_picker import ServicePicker
from gui.analysis.prices.glossary.definition_html import DefinitionHtml
from gui.analysis.prices.glossary.info_button import InfoButton
from gui.selection.pickers.provider_picker import ProviderPicker
from gui.theme import Theme
from models.cloud.enums import CloudProvider
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.compare.query import CompareQuery
from models.pricing.enums import (
    CompareControl,
    CompareMode,
    CostPeriod,
    FinOpsLever,
    OptimisationMethod,
    PriceIndicator,
    PriceValueMode,
    Redundancy,
    RegionAggregate,
    ResidencyRule,
)
from models.pricing.evolution.results.priced_product import PricedProduct
from models.pricing.growth.scenario import GrowthScenario
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.location.country_location import CountryLocation


class CompareControls(QWidget):
    """The pickers of the Compare mode: what is compared, where the company is, and how the prices are drawn.

    Attributes:
        MODES (ClassVar[List[Tuple[CompareMode, str]]]): The comparisons offered, and their labels.
        RESIDENCIES (ClassVar[List[Tuple[ResidencyRule, str]]]): The residency rules offered.
        REDUNDANCIES (ClassVar[List[Tuple[Redundancy, str]]]): The redundancies offered.
        AGGREGATES (ClassVar[List[Tuple[RegionAggregate, str]]]): The region aggregates offered.
        VALUES (ClassVar[List[Tuple[PriceValueMode, str]]]): The value modes offered.
        PERIODS (ClassVar[List[Tuple[CostPeriod, str]]]): The periods offered.
        METHODS (ClassVar[List[Tuple[OptimisationMethod, str]]]): The optimisation methods offered.
        draw_requested (pyqtSignal): Emitted when Compare is clicked.
        assumptions_requested (pyqtSignal): Emitted when the usage assumptions are asked for.
        glossary_requested (pyqtSignal): Emitted with an indicator's key when its ⓘ is clicked.
        services_wanted (pyqtSignal): Emitted with the category when the services of the equivalents are wanted.
        help (PricingHelp): The tooltips and the definitions.
        overrides (Dict[CloudProvider, List[str]]): The regions picked per provider.
        regions (Dict[CloudProvider, List[str]]): The regions offered per provider (the region picker).
        infos (List[InfoButton]): The ⓘ of the indicators of the comparison.
        lever_actions (Dict[FinOpsLever, QAction]): A checkable entry per FinOps lever (all on by default), in the
            menu of `levers_button`.
        logger (Logger): The controls logger.

    Notes:
        - The pickers shown follow the comparison: a profile for a use-case profile, a category for a use-case
          category, services for the equivalents, a scenario and a founding month for a growth scenario.
        - `query` writes the comparison asked, `summary` the one-line text of the folded bar.
    """

    MODES: ClassVar[List[Tuple[CompareMode, str]]] = [
        (CompareMode.PROFILE, "Use case · usage profile"),
        (CompareMode.CATEGORY, "Use case · category"),
        (CompareMode.EQUIVALENTS, "Equivalent services"),
        (CompareMode.GROWTH, "Growth scenario"),
        (CompareMode.OPTIMISE, "Optimise · best set of services"),
    ]
    METHODS: ClassVar[List[Tuple[OptimisationMethod, str]]] = [
        (OptimisationMethod.MILP, "Programme (packing, commitments)"),
        (OptimisationMethod.SEPARABLE, "Ranked (cheapest per item)"),
    ]
    RESIDENCIES: ClassVar[List[Tuple[ResidencyRule, str]]] = [
        (ResidencyRule.NEAREST, "Nearest region"),
        (ResidencyRule.JURISDICTION, "Same jurisdiction"),
        (ResidencyRule.COUNTRY, "Same country"),
        (ResidencyRule.ANYWHERE, "Anywhere"),
    ]
    REDUNDANCIES: ClassVar[List[Tuple[Redundancy, str]]] = [
        (Redundancy.SINGLE_ZONE, "Single zone"),
        (Redundancy.MULTI_ZONE, "Multi-zone"),
        (Redundancy.MULTI_REGION, "Multi-region"),
    ]
    AGGREGATES: ClassVar[List[Tuple[RegionAggregate, str]]] = [
        (RegionAggregate.MEDIAN, "Median of the regions"),
        (RegionAggregate.CHEAPEST, "Cheapest region"),
        (RegionAggregate.MEAN, "Mean of the regions"),
        (RegionAggregate.DEAREST, "Dearest region"),
        (RegionAggregate.BY_REGION, "By region"),
    ]
    VALUES: ClassVar[List[Tuple[PriceValueMode, str]]] = [
        (PriceValueMode.ABSOLUTE, "Absolute US dollars"),
        (PriceValueMode.REFERENCE_INDEX, "Index (reference = 100)"),
    ]
    PERIODS: ClassVar[List[Tuple[CostPeriod, str]]] = [(CostPeriod.MONTH, "$ / month"), (CostPeriod.YEAR, "$ / year")]

    draw_requested = pyqtSignal()
    assumptions_requested = pyqtSignal()
    glossary_requested = pyqtSignal(str)
    services_wanted = pyqtSignal(str)

    def __init__(self, theme: Theme, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Build the controls: a use-case profile, every provider and region, absolute US dollars per month.

        Args:
            theme (Theme): The application theme.
            help_texts (PricingHelp): The tooltips and the definitions.
            logger (Optional[Logger]): The controls logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.help = help_texts
        writer = DefinitionHtml(theme, self.logger)
        self.overrides: Dict[CloudProvider, List[str]] = {}
        self.regions: Dict[CloudProvider, List[str]] = {}
        self.mode_box = self._combo([(mode.value, label) for mode, label in self.MODES])
        self.profile_box = QComboBox()
        self.profile_box.setMinimumContentsLength(20)
        self.category_box = QComboBox()
        self.category_box.setMinimumContentsLength(18)
        self.services = ServicePicker(theme, self.logger)
        self.scenario_box = QComboBox()
        self.founded = QDateEdit(QDate.currentDate().addYears(-6))
        self.founded.setDisplayFormat("yyyy-MM")
        self.founded.setCalendarPopup(True)
        self.partial_box = QCheckBox(self.help.title("controls", CompareControl.PARTIAL.value))
        self.assumptions_button = QPushButton(self.help.title("controls", CompareControl.ASSUMPTIONS.value))
        self.providers = ProviderPicker(theme, list(CloudProvider), self.logger)
        self.country_box = QComboBox()
        self.country_box.addItem("No location (every region)", "")
        self.residency_box = self._combo([(rule.value, label) for rule, label in self.RESIDENCIES])
        self.redundancy_box = self._combo([(level.value, label) for level, label in self.REDUNDANCIES])
        self.regions_button = QToolButton()
        self.regions_button.setText("Regions…")
        self.regions_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.regions_menu = QMenu(self.regions_button)
        self.regions_button.setMenu(self.regions_menu)
        self.aggregate_box = self._combo([(how.value, label) for how, label in self.AGGREGATES])
        self.value_box = self._combo([(mode.value, label) for mode, label in self.VALUES])
        self.reference_box = QComboBox()
        for provider in CloudProvider:
            self.reference_box.addItem(theme.PROVIDER_LABELS.get(provider, provider.value), provider.value)
        self.period_box = self._combo([(period.value, label) for period, label in self.PERIODS])
        self.method_box = self._combo([(method.value, label) for method, label in self.METHODS])
        self.alternatives_box = QSpinBox()
        self.alternatives_box.setRange(0, 20)
        self.alternatives_box.setValue(4)
        self.alternatives_box.setPrefix("alternatives: ")
        self.levers_button = QToolButton()
        self.levers_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.levers_menu = QMenu(self.levers_button)
        self.levers_button.setMenu(self.levers_menu)
        self.lever_actions: Dict[FinOpsLever, QAction] = {}
        for lever in FinOpsLever:
            action = QAction(self.help.title("controls", f"lever-{lever.value}"), self.levers_menu)
            action.setCheckable(True)
            action.setChecked(True)
            action.setToolTip(self.help.text("controls", f"lever-{lever.value}"))
            action.toggled.connect(self._on_levers)
            self.levers_menu.addAction(action)
            self.lever_actions[lever] = action
        self.levers_menu.setToolTipsVisible(True)
        self._on_levers()
        self.co_locate_box = QCheckBox(self.help.title("controls", CompareControl.CO_LOCATE.value))
        self.co_locate_box.setChecked(True)
        self.draw_button = QPushButton(self.help.title("controls", CompareControl.DRAW.value))
        self.draw_button.setObjectName("primary")
        for widget, control in (
            (self.mode_box, CompareControl.MODE),
            (self.profile_box, CompareControl.PROFILE),
            (self.category_box, CompareControl.CATEGORY),
            (self.services, CompareControl.SERVICES),
            (self.scenario_box, CompareControl.SCENARIO),
            (self.founded, CompareControl.FOUNDED),
            (self.partial_box, CompareControl.PARTIAL),
            (self.assumptions_button, CompareControl.ASSUMPTIONS),
            (self.providers, CompareControl.PROVIDERS),
            (self.country_box, CompareControl.COUNTRY),
            (self.residency_box, CompareControl.RESIDENCY),
            (self.redundancy_box, CompareControl.REDUNDANCY),
            (self.regions_button, CompareControl.OVERRIDES),
            (self.aggregate_box, CompareControl.AGGREGATE),
            (self.value_box, CompareControl.VALUE_MODE),
            (self.reference_box, CompareControl.REFERENCE),
            (self.period_box, CompareControl.PERIOD),
            (self.draw_button, CompareControl.DRAW),
            (self.method_box, CompareControl.METHOD),
            (self.alternatives_box, CompareControl.ALTERNATIVES),
            (self.levers_button, CompareControl.LEVERS),
            (self.co_locate_box, CompareControl.CO_LOCATE),
        ):
            widget.setToolTip(self.help.text("controls", control.value))
        self.infos = [
            InfoButton(indicator.value, help_texts, writer, self.logger)
            for indicator in (
                PriceIndicator.WORKLOAD_COST,
                PriceIndicator.CATEGORY_MEDIAN,
                PriceIndicator.CUMULATIVE_COST,
                PriceIndicator.FREE_SAVED,
                PriceIndicator.REGION_DISTANCE,
                PriceIndicator.REFERENCE_INDEX,
                PriceIndicator.CONFIGURATION_GAP,
            )
        ]
        for button in self.infos:
            button.requested.connect(self.glossary_requested)
        info = {button.key: button for button in self.infos}
        what = self._row(
            "What",
            [
                self.mode_box,
                self.profile_box,
                info[PriceIndicator.WORKLOAD_COST.value],
                self.category_box,
                info[PriceIndicator.CATEGORY_MEDIAN.value],
                self.services,
                self.scenario_box,
                self.founded,
                info[PriceIndicator.CUMULATIVE_COST.value],
                info[PriceIndicator.FREE_SAVED.value],
                self.method_box,
                self.alternatives_box,
                self.levers_button,
                self.co_locate_box,
                info[PriceIndicator.CONFIGURATION_GAP.value],
                self.partial_box,
                self.assumptions_button,
            ],
        )
        where = self._row(
            "Where",
            [
                self.providers,
                self.country_box,
                self.residency_box,
                self.redundancy_box,
                self.regions_button,
                info[PriceIndicator.REGION_DISTANCE.value],
            ],
        )
        how = self._row(
            "How",
            [
                self.aggregate_box,
                self.value_box,
                self.reference_box,
                info[PriceIndicator.REFERENCE_INDEX.value],
                self.period_box,
                self.draw_button,
            ],
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for row in (what, where, how):
            layout.addLayout(row)
        self.mode_box.currentIndexChanged.connect(self._on_mode)
        self.value_box.currentIndexChanged.connect(self._on_value_mode)
        self.category_box.currentIndexChanged.connect(self._on_category)
        self.assumptions_button.clicked.connect(self.assumptions_requested)
        self.draw_button.clicked.connect(self.draw_requested)
        self.regions_menu.aboutToShow.connect(self._fill_regions)
        self._on_mode()
        self._on_value_mode()
        self.logger.debug("Compare controls built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _combo(self, entries: Sequence[Tuple[str, str]]) -> QComboBox:
        """Build a combo box of values and their labels.

        Args:
            entries (Sequence[Tuple[str, str]]): Each value and its label.

        Returns:
            QComboBox: The box, its first entry picked.
        """
        box = QComboBox()
        for value, label in entries:
            box.addItem(label, value)
        return box

    def _row(self, title: str, widgets: Sequence[QWidget]) -> QHBoxLayout:
        """Lay a row of pickers out after its title.

        Args:
            title (str): What the row sets.
            widgets (Sequence[QWidget]): Its pickers.

        Returns:
            QHBoxLayout: The row.
        """
        row = QHBoxLayout()
        row.setSpacing(6)
        label = QLabel(f"<b>{title}</b>")
        label.setFixedWidth(48)
        row.addWidget(label)
        for widget in widgets:
            row.addWidget(widget)
        row.addStretch(1)
        return row

    def _mode(self) -> CompareMode:
        """Get the comparison picked.

        Returns:
            CompareMode: The comparison.
        """
        return CompareMode(str(self.mode_box.currentData()))

    def _on_levers(self) -> None:
        """Say on the levers button how many FinOps levers are on."""
        on = sum(1 for action in self.lever_actions.values() if action.isChecked())
        self.levers_button.setText(
            f"{self.help.title('controls', CompareControl.LEVERS.value)} ({on}/{len(FinOpsLever)})"
        )
        self.logger.debug("%d FinOps levers on.", on)

    def _on_mode(self) -> None:
        """Show the pickers of the comparison picked."""
        mode = self._mode()
        shown = {
            self.profile_box: mode in (CompareMode.PROFILE, CompareMode.OPTIMISE),
            self.method_box: mode == CompareMode.OPTIMISE,
            self.alternatives_box: mode == CompareMode.OPTIMISE,
            self.levers_button: mode in (CompareMode.OPTIMISE, CompareMode.GROWTH),
            self.co_locate_box: mode == CompareMode.OPTIMISE,
            self.category_box: mode in (CompareMode.CATEGORY, CompareMode.EQUIVALENTS),
            self.services: mode == CompareMode.EQUIVALENTS,
            self.scenario_box: mode == CompareMode.GROWTH,
            self.founded: mode == CompareMode.GROWTH,
            self.partial_box: mode in (CompareMode.PROFILE, CompareMode.GROWTH),
            self.assumptions_button: mode in (CompareMode.PROFILE, CompareMode.GROWTH, CompareMode.OPTIMISE),
            self.period_box: mode in (CompareMode.PROFILE, CompareMode.GROWTH),
        }
        for widget, visible in shown.items():
            widget.setVisible(visible)
        for button in self.infos:
            button.setVisible(
                {
                    PriceIndicator.WORKLOAD_COST.value: mode in (CompareMode.PROFILE, CompareMode.OPTIMISE),
                    PriceIndicator.CONFIGURATION_GAP.value: mode == CompareMode.OPTIMISE,
                    PriceIndicator.CATEGORY_MEDIAN.value: mode in (CompareMode.CATEGORY, CompareMode.EQUIVALENTS),
                    PriceIndicator.CUMULATIVE_COST.value: mode == CompareMode.GROWTH,
                    PriceIndicator.FREE_SAVED.value: mode == CompareMode.GROWTH,
                }.get(button.key, True)
            )
        self.logger.debug("Compare mode %s picked.", mode.value)

    def _on_value_mode(self) -> None:
        """Offer the reference provider only for the reference index."""
        self.reference_box.setEnabled(str(self.value_box.currentData()) == PriceValueMode.REFERENCE_INDEX.value)

    def _on_category(self) -> None:
        """Ask for the services of the category picked, for the equivalents."""
        category = str(self.category_box.currentData() or "")
        if category and self._mode() == CompareMode.EQUIVALENTS:
            self.services_wanted.emit(category)

    def _override(self, provider: CloudProvider, code: str, checked: bool) -> None:
        """Pick or unpick a region of a provider.

        Args:
            provider (CloudProvider): The provider.
            code (str): The region.
            checked (bool): Whether it is picked.
        """
        picked = [region for region in self.overrides.get(provider, []) if region != code]
        if checked:
            picked.append(code)
        if picked:
            self.overrides[provider] = picked
        else:
            self.overrides.pop(provider, None)
        self.regions_button.setText(f"Regions… ({sum(len(codes) for codes in self.overrides.values())})")
        self.logger.info("Regions picked at %s: %s.", provider.value, ", ".join(picked) or "the location's")

    def _clear_overrides(self) -> None:
        """Forget every region picked: the company location chooses again."""
        self.overrides.clear()
        self.regions_button.setText("Regions…")
        self.logger.info("Regions picked cleared: the company location chooses every provider's.")

    def _fill_regions(self) -> None:
        """Fill the region picker: a sub-menu per provider, its regions checkable."""
        self.regions_menu.clear()
        clear = QAction("Use the company location for every provider", self.regions_menu)
        clear.triggered.connect(self._clear_overrides)
        self.regions_menu.addAction(clear)
        self.regions_menu.addSeparator()
        if not self.regions:
            empty = QAction("The regions are read at the first comparison", self.regions_menu)
            empty.setEnabled(False)
            self.regions_menu.addAction(empty)
        for provider, codes in sorted(self.regions.items(), key=lambda pair: pair[0].value):
            sub = self.regions_menu.addMenu(f"{provider.value} ({len(self.overrides.get(provider, []))} picked)")
            if sub is None:
                continue
            for code in codes[:80]:
                action = QAction(code, sub)
                action.setCheckable(True)
                action.setChecked(code in self.overrides.get(provider, []))
                action.toggled.connect(lambda checked, p=provider, c=code: self._override(p, c, checked))
                sub.addAction(action)

    ############################
    # Publicly Exposed Methods #
    ############################

    def set_profiles(self, profiles: Sequence[UsageProfile]) -> None:
        """Offer the usage profiles, the one picked kept.

        Args:
            profiles (Sequence[UsageProfile]): The profiles.
        """
        current = self.profile_box.currentData()
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        for profile in profiles:
            segment = f" · {profile.segment.value}" if profile.segment else ""
            self.profile_box.addItem(f"{profile.name}{segment}", profile.name)
        index = self.profile_box.findData(current)
        self.profile_box.setCurrentIndex(max(index, 0))
        self.profile_box.blockSignals(False)
        self.logger.debug("%d usage profiles offered.", len(profiles))

    def set_scenarios(self, scenarios: Sequence[GrowthScenario]) -> None:
        """Offer the growth scenarios.

        Args:
            scenarios (Sequence[GrowthScenario]): The scenarios.
        """
        self.scenario_box.clear()
        for scenario in scenarios:
            self.scenario_box.addItem(scenario.title, scenario.key)
            self.scenario_box.setItemData(self.scenario_box.count() - 1, scenario.description, 3)
        self.logger.debug("%d growth scenarios offered.", len(scenarios))

    def set_countries(self, countries: Sequence[CountryLocation]) -> None:
        """Offer the company locations.

        Args:
            countries (Sequence[CountryLocation]): The countries, by name.
        """
        for country in sorted(countries, key=lambda known: known.name):
            self.country_box.addItem(f"{country.name} ({country.jurisdiction.upper()})", country.code)
        self.logger.debug("%d company locations offered.", len(countries))

    def set_categories(self, categories: Sequence[Tuple[str, str, int]]) -> None:
        """Offer the categories with priced services.

        Args:
            categories (Sequence[Tuple[str, str, int]]): The key, title and services of each category.
        """
        current = self.category_box.currentData()
        self.category_box.blockSignals(True)
        self.category_box.clear()
        for key, title, count in categories:
            self.category_box.addItem(f"{title} ({count})", key)
        index = self.category_box.findData(current)
        self.category_box.setCurrentIndex(max(index, 0))
        self.category_box.blockSignals(False)
        self.logger.debug("%d categories offered.", len(categories))

    def set_services(self, products: Sequence[PricedProduct]) -> None:
        """Offer the services of the category, for the equivalents.

        Args:
            products (Sequence[PricedProduct]): The services.
        """
        self.services.set_services(products)

    def set_regions(self, regions: Dict[CloudProvider, List[str]]) -> None:
        """Offer each provider's stored regions in the region picker.

        Args:
            regions (Dict[CloudProvider, List[str]]): The regions of each provider, the most priced first.
        """
        self.regions = dict(regions)
        self.logger.debug("Regions of %d providers offered.", len(regions))

    def query(self) -> CompareQuery:
        """Write the comparison asked.

        Returns:
            CompareQuery: The comparison.
        """
        founded = self.founded.date()
        picked = self.providers.picked()
        return CompareQuery(
            mode=self._mode(),
            providers=picked or [],
            country=str(self.country_box.currentData() or ""),
            residency=ResidencyRule(str(self.residency_box.currentData())),
            redundancy=Redundancy(str(self.redundancy_box.currentData())),
            overrides=dict(self.overrides),
            aggregate=RegionAggregate(str(self.aggregate_box.currentData())),
            value_mode=PriceValueMode(str(self.value_box.currentData())),
            reference=CloudProvider(str(self.reference_box.currentData())),
            profile=str(self.profile_box.currentData() or "") or None,
            category=str(self.category_box.currentData() or "") or None,
            product_ids=self.services.picked_ids(),
            scenario=str(self.scenario_box.currentData() or "") or None,
            founded=date(founded.year(), founded.month(), 1),
            period=CostPeriod(str(self.period_box.currentData())),
            partial=self.partial_box.isChecked(),
            method=OptimisationMethod(str(self.method_box.currentData())),
            alternatives=self.alternatives_box.value(),
            levers=[lever.value for lever, action in self.lever_actions.items() if action.isChecked()],
            co_locate=self.co_locate_box.isChecked(),
        )

    def summary(self) -> str:
        """Describe the comparison asked in one line (the folded bar).

        Returns:
            str: E.g. `Use case · usage profile: Startup MVP SaaS · France, same jurisdiction · $ / month`.
        """
        query = self.query()
        subject = {
            CompareMode.PROFILE: query.profile,
            CompareMode.CATEGORY: query.category,
            CompareMode.EQUIVALENTS: f"{len(query.product_ids)} services",
            CompareMode.GROWTH: f"{query.scenario} from {query.founded:%Y-%m}" if query.founded else query.scenario,
            CompareMode.OPTIMISE: f"{query.profile} ({self.method_box.currentText().lower()})",
        }[query.mode]
        where = self.country_box.currentText() if query.country else "every region"
        values = self.value_box.currentText()
        if query.value_mode == PriceValueMode.REFERENCE_INDEX:
            values = f"index, {self.reference_box.currentText()} = 100"
        return (
            f"{self.mode_box.currentText()}: {subject or '—'} · {where}, {self.residency_box.currentText().lower()}, "
            f"{self.redundancy_box.currentText().lower()} · {self.aggregate_box.currentText().lower()} · {values}"
            f"{' · ' + self.period_box.currentText() if self.period_box.isVisibleTo(self) else ''}"
        )
