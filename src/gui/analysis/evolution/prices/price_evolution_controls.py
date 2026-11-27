from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QPushButton, QWidget

# First Party Imports.
from gui.analysis.evolution.prices.service_picker import ServicePicker
from gui.selection.pickers.provider_picker import ProviderPicker
from gui.theme import Theme
from models.cloud.enums import CloudProvider, PriceUnit
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.enums import PriceLineMode, PricingControl
from models.pricing.evolution.price_evolution_query import PriceEvolutionQuery
from models.pricing.evolution.results.priced_product import PricedProduct
from models.pricing.help.pricing_help import PricingHelp


class PriceEvolutionControls(QWidget):
    """The pickers of the price evolution chart: providers, category, services, unit, region, equivalents and mode.

    Attributes:
        MODES (ClassVar[Tuple[Tuple[PriceLineMode, str], ...]]): The line modes offered and their labels, the default
            first.
        UNCOMPARED (ClassVar[Tuple[PriceUnit, ...]]): The units not offered (compared to nothing).
        NO_PROFILE (ClassVar[str]): The entry of the profile picker drawing the services instead.
        scope_changed (pyqtSignal): Emitted when the providers or the category change (the services offered follow).
        services_changed (pyqtSignal): Emitted when the services picked change (the regions offered follow).
        draw_requested (pyqtSignal): Emitted when Draw is clicked.
        help (PricingHelp): The titles and tooltips of the controls.
        providers (ProviderPicker): The providers.
        category_box (QComboBox): The category of the services offered and of the provider lines.
        services (ServicePicker): The services drawn.
        unit_box (QComboBox): The unit compared, automatic by default.
        region_box (QComboBox): The only region read, every region by default.
        on_demand_box (QCheckBox): Whether only the on-demand prices are read.
        equivalents_box (QCheckBox): Whether the equivalent services of the other providers are added.
        partial_box (QCheckBox): Whether the partial correspondences are added too.
        mode_box (QComboBox): The like-for-like change, the monthly median of each service, or the prices of one
            service.
        profile_box (QComboBox): The usage profile priced instead of the services, none by default.
        draw_button (QPushButton): Draws the chart.
        logger (Logger): The controls logger.

    Notes:
        Two rows, so that they fit in the header of the card: what is drawn, then how.
    """

    MODES: ClassVar[Tuple[Tuple[PriceLineMode, str], ...]] = (
        (PriceLineMode.LIKE_FOR_LIKE, "Like-for-like (USD)"),
        (PriceLineMode.MEDIAN, "Median per month (USD)"),
        (PriceLineMode.DETAIL, "Detail of a service"),
    )
    UNCOMPARED: ClassVar[Tuple[PriceUnit, ...]] = (PriceUnit.OTHER, PriceUnit.ONE_TIME)
    NO_PROFILE: ClassVar[str] = "No usage profile"

    scope_changed = pyqtSignal()
    services_changed = pyqtSignal()
    draw_requested = pyqtSignal()

    def __init__(self, theme: Theme, help_texts: PricingHelp, logger: Optional[Logger] = None) -> None:
        """Build the controls, every provider and no service picked.

        Args:
            theme (Theme): The application theme.
            help_texts (PricingHelp): The titles and tooltips of the controls.
            logger (Optional[Logger]): The controls logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.help = help_texts
        self.providers = ProviderPicker(theme, list(CloudProvider))
        self.category_box = QComboBox()
        self.category_box.addItem("Every category", "")
        self.services = ServicePicker(theme)
        self.unit_box = QComboBox()
        self.unit_box.addItem("Automatic unit", "")
        for unit in PriceUnit:
            if unit not in self.UNCOMPARED:
                self.unit_box.addItem(f"Per {unit.value}", unit.value)
        self.region_box = QComboBox()
        self.region_box.addItem("Every region", "")
        self.on_demand_box = QCheckBox(self.help.title("controls", PricingControl.ON_DEMAND.value))
        self.on_demand_box.setChecked(True)
        self.equivalents_box = QCheckBox(self.help.title("controls", PricingControl.EQUIVALENTS.value))
        self.partial_box = QCheckBox(self.help.title("controls", PricingControl.PARTIAL.value))
        self.partial_box.setEnabled(False)
        self.mode_box = QComboBox()
        for mode, label in self.MODES:
            self.mode_box.addItem(label, mode.value)
        self.profile_box = QComboBox()
        self.profile_box.addItem(self.NO_PROFILE, "")
        self.profile_box.setMinimumContentsLength(18)
        self.profile_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.draw_button = QPushButton(self.help.title("controls", PricingControl.DRAW.value))
        self.draw_button.setObjectName("primary")
        for widget, control in (
            (self.providers, PricingControl.PROVIDERS),
            (self.category_box, PricingControl.CATEGORY),
            (self.services, PricingControl.SERVICES),
            (self.unit_box, PricingControl.UNIT),
            (self.region_box, PricingControl.REGIONS),
            (self.on_demand_box, PricingControl.ON_DEMAND),
            (self.equivalents_box, PricingControl.EQUIVALENTS),
            (self.partial_box, PricingControl.PARTIAL),
            (self.mode_box, PricingControl.MODE),
            (self.profile_box, PricingControl.PROFILE),
            (self.draw_button, PricingControl.DRAW),
        ):
            widget.setToolTip(self.help.text("controls", control.value))
        layout = QGridLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(4)
        what = QHBoxLayout()
        for widget in (self.providers, self.category_box, self.services, self.unit_box, self.region_box):
            what.addWidget(widget)
        how = QHBoxLayout()
        for widget in (
            self.on_demand_box,
            self.equivalents_box,
            self.partial_box,
            self.mode_box,
            self.profile_box,
            self.draw_button,
        ):
            how.addWidget(widget)
        layout.addLayout(what, 0, 0)
        layout.addLayout(how, 1, 0)
        self.providers.changed.connect(self.scope_changed)
        self.category_box.currentIndexChanged.connect(self._on_category)
        self.services.changed.connect(self.services_changed)
        self.equivalents_box.toggled.connect(self._on_equivalents)
        self.profile_box.currentIndexChanged.connect(self._on_profile)
        self.draw_button.clicked.connect(self.draw_requested)
        self.logger.debug("Price evolution controls built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _on_category(self, index: int) -> None:
        """Tell that the category changed.

        Args:
            index (int): The category picked.
        """
        self.logger.debug("Category %r picked.", self.category_box.itemData(index))
        self.scope_changed.emit()

    def _on_equivalents(self, checked: bool) -> None:
        """Offer the partial matches only with the equivalents (and without profile).

        Args:
            checked (bool): Whether the equivalents are added.
        """
        self.partial_box.setEnabled(checked and not str(self.profile_box.currentData() or ""))
        self.logger.debug("Equivalents %s.", "added" if checked else "left out")

    def _on_profile(self, index: int) -> None:
        """Disable the pickers of the services while a profile is priced (its items name what is priced).

        Args:
            index (int): The profile picked, 0 for none.
        """
        priced = index > 0
        for widget in (self.category_box, self.services, self.unit_box, self.equivalents_box, self.mode_box):
            widget.setEnabled(not priced)
        self.partial_box.setEnabled(not priced and self.equivalents_box.isChecked())
        description = str(self.profile_box.itemData(index, Qt.ItemDataRole.ToolTipRole) or "")
        self.profile_box.setToolTip(description or self.help.text("controls", PricingControl.PROFILE.value))
        self.logger.info("Usage profile %r picked.", str(self.profile_box.currentData() or "") or "none")

    ############################
    # Publicly Exposed Methods #
    ############################

    def picked_providers(self) -> List[CloudProvider]:
        """Get the providers picked.

        Returns:
            List[CloudProvider]: The providers checked, empty when every provider is (no filter).
        """
        return self.providers.picked() or []

    def category(self) -> str:
        """Get the category picked.

        Returns:
            str: Its slug, empty for every category.
        """
        return str(self.category_box.currentData() or "")

    def set_categories(self, categories: Sequence[Tuple[str, str, int]], default: str) -> None:
        """Offer the categories with priced services, keeping the one picked (else the default).

        Args:
            categories (Sequence[Tuple[str, str, int]]): Each category's slug, name and priced services.
            default (str): The category picked when none is.
        """
        current = self.category() or default
        self.category_box.blockSignals(True)
        self.category_box.clear()
        self.category_box.addItem("Every category", "")
        for slug, name, count in categories:
            self.category_box.addItem(f"{name} ({count})", slug)
        found = self.category_box.findData(current)
        self.category_box.setCurrentIndex(found if found >= 0 else 0)
        self.category_box.blockSignals(False)
        self.logger.info("%d categories offered, %r picked.", len(categories), self.category())
        self.scope_changed.emit()

    def set_services(self, products: Sequence[PricedProduct]) -> None:
        """Offer some services.

        Args:
            products (Sequence[PricedProduct]): The services, by provider and name.
        """
        self.services.set_services(products)

    def set_regions(self, regions: Sequence[str]) -> None:
        """Offer some regions, keeping the one picked when still offered.

        Args:
            regions (Sequence[str]): The regions, the most priced first.
        """
        current = str(self.region_box.currentData() or "")
        self.region_box.blockSignals(True)
        self.region_box.clear()
        self.region_box.addItem("Every region", "")
        for region in regions:
            self.region_box.addItem(region, region)
        found = self.region_box.findData(current)
        self.region_box.setCurrentIndex(found if found >= 0 else 0)
        self.region_box.blockSignals(False)
        self.logger.debug("%d regions offered.", len(regions))

    def profile(self) -> str:
        """Get the usage profile picked.

        Returns:
            str: Its name, empty for none.
        """
        return str(self.profile_box.currentData() or "")

    def set_profiles(self, profiles: Sequence[UsageProfile]) -> None:
        """Offer some usage profiles, keeping the one picked when still offered.

        Args:
            profiles (Sequence[UsageProfile]): The profiles, by name.
        """
        current = self.profile()
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        self.profile_box.addItem(self.NO_PROFILE, "")
        for profile in profiles:
            self.profile_box.addItem(profile.name, profile.name)
            self.profile_box.setItemData(self.profile_box.count() - 1, profile.description, Qt.ItemDataRole.ToolTipRole)
        found = self.profile_box.findData(current) if current else 0
        self.profile_box.setCurrentIndex(found if found >= 0 else 0)
        self.profile_box.blockSignals(False)
        self._on_profile(self.profile_box.currentIndex())
        self.logger.debug("%d usage profiles offered.", len(profiles))

    def query(self) -> PriceEvolutionQuery:
        """Get what is picked.

        Returns:
            PriceEvolutionQuery: The providers, services, unit, region, equivalents and mode picked.
        """
        unit = str(self.unit_box.currentData() or "")
        region = str(self.region_box.currentData() or "")
        return PriceEvolutionQuery(
            providers=self.picked_providers(),
            product_ids=self.services.picked_ids(),
            category=self.category() or None,
            unit=PriceUnit(unit) if unit else None,
            regions=[region] if region else [],
            on_demand=self.on_demand_box.isChecked(),
            mode=PriceLineMode(str(self.mode_box.currentData())),
            equivalents=self.equivalents_box.isChecked(),
            partial=self.partial_box.isChecked() and self.equivalents_box.isChecked(),
            profile=self.profile() or None,
        )
