from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from PyQt6 import sip
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from analytics.prices.costing.usage_profile_seeder import UsageProfileSeeder
from analytics.prices.costing.workload_coster import WorkloadCoster
from gui.catalogues.rows.row_editor_dialog import RowEditorDialog
from gui.correspondence.prices.concept.result_table import ResultTable
from gui.prices.profiles.profile_catalog import ProfileCatalog
from gui.prices.rows.price_edits import PriceEdits
from gui.prices.rows.price_layouts import PriceLayouts
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.enums import CloudProvider, PriceTerm
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.storage.enums import StorageTable
from storage.exception import StorageError
from storage.mappers.row_store import RowValue
from storage.storage import Storage


class WorkloadCostView(QWidget):
    """The monthly cost of a workload (a usage profile) at each provider shown, with the cost of each item.

    Attributes:
        EDITOR (ClassVar[type[RowEditorDialog]]): The form of a usage profile.
        CURRENCY (ClassVar[str]): The currency of the costs.
        QUOTES (ClassVar[List[Tuple[str, str]]]): The columns of the costs.
        ITEMS (ClassVar[List[Tuple[str, str]]]): The columns of the cost of each item of the selected cost.
        COMMITMENTS (ClassVar[List[Tuple[str, Optional[PriceTerm]]]]): The commitment choices: the items' own
            pricing model and term, or the commitment prices of a term for every item.
        CHEAPEST (ClassVar[str]): The region choice pricing each item in its cheapest region.
        REGION_LIMIT (ClassVar[int]): The regions offered at most.
        edited (pyqtSignal): Emitted with what was written, once a profile is created, changed or deleted.
        loop (StorageLoop): The storage thread of the GUI.
        layouts (PriceLayouts): The form of a profile.
        edits (PriceEdits): The writes of the profiles.
        profiles (Dict[str, UsageProfile]): The stored profiles, by name.
        providers (List[CloudProvider]): The providers costed (the columns of the diagram).
        generation (int): The number of reads asked for, so that only the latest one is shown.
        profile_box (QComboBox): Picks the profile costed.
        new_button, edit_button, delete_button (QPushButton): Create, change or delete a profile.
        free_box (QCheckBox): Whether the free tiers lower the costs.
        commitment_box (QComboBox): The commitment term of every item, or the items' own.
        region_box (QComboBox): The region priced (typed or picked), or the cheapest region of each item.
        loaded (bool): Whether the profiles were read once (the regions are then read with the providers).
        region_generation (int): The number of region reads asked for, so that only the latest one is shown.
        compute_button (QPushButton): Costs the profile at the providers.
        caption (QLabel): What the tables show, or why they are empty.
        quotes (ResultTable): One cost per provider.
        items (ResultTable): The cost of each item of the selected provider.
        logger (Logger): The view logger.

    Notes:
        - The shipped profiles (`conf/prices/usage-profiles.yaml`, by company segment) are written when missing or
          outdated (`UsageProfileSeeder`), then edited here like any row: the form is the profile's model, its items
          typed as JSON (the Usage profiles menu offers a richer form).
        - Followed by the window's `ProfileCatalog` (`follow`), the list of profiles changes with the Usage
          profiles menu, and a change made here reads the catalog again.
        - A profile is costed on demand: each item gets the cheapest compliant price of each provider (its unit,
          concept and attribute minimums), in the item's model and term (on demand, reserved, savings plan...),
          the free tiers applied when the box is checked (`WorkloadCoster`). The costs are cached
          (`price_quotes`) until a price or the profile changes.
        - A commitment of 1 or 3 years prices every item with the reserved, savings-plan or committed prices of
          that term. A region prices every item there (the region names are the providers' own, so a region of
          one provider leaves the others unpriced), the cheapest region of each item by default.
    """

    EDITOR: ClassVar[type[RowEditorDialog]] = RowEditorDialog
    CURRENCY: ClassVar[str] = "USD"
    QUOTES: ClassVar[List[Tuple[str, str]]] = [
        ("Provider", "provider"),
        ("Region", "region"),
        ("Monthly", "monthly_total"),
        ("Currency", "currency"),
        ("Options", "options"),
        ("Items", "breakdown"),
        ("Computed", "computed_at"),
    ]
    ITEMS: ClassVar[List[Tuple[str, str]]] = [
        ("Item", "label"),
        ("Service", "service"),
        ("Price", "sku_key"),
        ("Region", "region"),
        ("Quantity", "quantity"),
        ("Unit", "unit"),
        ("Unit price", "unit_price"),
        ("Monthly", "monthly_cost"),
        ("Model", "model"),
        ("Term", "term"),
        ("No price", "missing"),
    ]
    COMMITMENTS: ClassVar[List[Tuple[str, Optional[PriceTerm]]]] = [
        ("On demand (items' own)", None),
        ("1-year commitment", PriceTerm.ONE_YEAR),
        ("3-year commitment", PriceTerm.THREE_YEARS),
    ]
    CHEAPEST: ClassVar[str] = "Cheapest region"
    REGION_LIMIT: ClassVar[int] = 300

    edited = pyqtSignal(str)

    def __init__(self, loop: StorageLoop, logger: Optional[Logger] = None) -> None:
        """Build the view, its profiles read by `load`.

        Args:
            loop (StorageLoop): The storage thread of the GUI.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.logger = logger if logger else getLogger(__name__)
        self.loop = loop
        self.layouts = PriceLayouts(self.logger)
        self.edits = PriceEdits(self.logger)
        self.profiles: Dict[str, UsageProfile] = {}
        self.providers: List[CloudProvider] = []
        self.generation = 0
        self.profile_box = QComboBox()
        self.profile_box.setToolTip("The workload costed: its consumptions per month")
        self.new_button = QPushButton("New\u2026")
        self.new_button.setToolTip("Create a usage profile")
        self.edit_button = QPushButton("Edit\u2026")
        self.edit_button.setToolTip("Change the usage profile chosen (its items as JSON)")
        self.delete_button = QPushButton("Delete")
        self.delete_button.setToolTip("Delete the usage profile chosen")
        self.free_box = QCheckBox("Free tiers")
        self.free_box.setChecked(True)
        self.free_box.setToolTip("Lower the costs by the free tiers and free usage of each provider")
        self.commitment_box = QComboBox()
        self.commitment_box.setToolTip("Price every item with the commitment prices of a term, or as the item says")
        for label, term in self.COMMITMENTS:
            self.commitment_box.addItem(label, term.value if term is not None else None)
        self.region_box = QComboBox()
        self.region_box.setEditable(True)
        self.region_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.region_box.setToolTip("The region every item is priced in (type or pick one), or the cheapest of each")
        self.region_box.addItem(self.CHEAPEST, None)
        self.loaded = False
        self.region_generation = 0
        self.compute_button = QPushButton("Compute costs")
        self.compute_button.setToolTip("Cost the profile at each provider column of the diagram")
        self.caption = QLabel()
        self.caption.setObjectName("muted")
        self.caption.setWordWrap(True)
        self.quotes = ResultTable(self.QUOTES, self.logger)
        self.items = ResultTable(self.ITEMS, self.logger)
        self._build_layout()
        self.new_button.clicked.connect(self.add_profile)
        self.edit_button.clicked.connect(self.edit_profile)
        self.delete_button.clicked.connect(self.delete_profile)
        self.compute_button.clicked.connect(self.compute)
        selection = self.quotes.selectionModel()
        if selection is not None:
            selection.selectionChanged.connect(self._on_quote_selected)
        self.caption.setText("Pick a usage profile, then compute its costs at the provider columns.")
        self.logger.debug("Workload cost view built.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _build_layout(self) -> None:
        """Lay the profile picker and its buttons, the options, then the costs and their items out."""
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.profile_box, 1)
        for button in (self.new_button, self.edit_button, self.delete_button):
            top.addWidget(button)
        options = QHBoxLayout()
        options.addWidget(self.free_box)
        options.addWidget(self.commitment_box)
        options.addWidget(self.region_box, 1)
        options.addWidget(self.compute_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(top)
        layout.addLayout(options)
        layout.addWidget(self.caption)
        layout.addWidget(self.quotes, 1)
        layout.addWidget(self.items, 1)
        self.logger.debug("Workload cost view laid out.")

    def _profile(self) -> Optional[UsageProfile]:
        """Get the profile chosen.

        Returns:
            Optional[UsageProfile]: The profile, `None` when there is none.
        """
        return self.profiles.get(str(self.profile_box.currentData() or ""))

    def _region(self) -> Optional[str]:
        """Get the region chosen.

        Returns:
            Optional[str]: The region typed or picked, `None` for the cheapest region of each item.
        """
        text = self.region_box.currentText().strip()
        return None if not text or text == self.CHEAPEST else text

    def _commitment(self) -> Optional[PriceTerm]:
        """Get the commitment chosen.

        Returns:
            Optional[PriceTerm]: The term of every item, `None` for the items' own model and term.
        """
        value = self.commitment_box.currentData()
        return PriceTerm(str(value)) if value else None

    def _on_regions(self, generation: int, regions: List[str]) -> None:
        """Offer the regions of the providers, the region typed kept (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            regions (List[str]): The regions of the current prices of the providers.
        """
        if sip.isdeleted(self) or generation != self.region_generation:
            self.logger.debug("Outdated workload regions of read %d dropped.", generation)
            return
        typed = self.region_box.currentText()
        self.region_box.blockSignals(True)
        self.region_box.clear()
        self.region_box.addItem(self.CHEAPEST, None)
        for region in regions:
            self.region_box.addItem(region, region)
        self.region_box.setEditText(typed or self.CHEAPEST)
        self.region_box.blockSignals(False)
        if not regions:
            self.logger.warning("No region is priced at the provider columns.")
        self.logger.debug("%d workload regions offered.", len(regions))

    def _read_regions(self) -> None:
        """Read the regions of the current prices of the providers costed."""
        self.region_generation += 1
        generation, limit = self.region_generation, self.REGION_LIMIT
        providers: List[RowValue] = [provider.value for provider in self.providers]
        if not providers:
            self.logger.debug("No provider column: no region to offer.")
            return
        self.logger.debug("Reading the regions of %d providers.", len(providers))
        self.loop.submit(
            lambda storage: storage.prices.values("region", {"provider": providers}, limit),
            lambda regions: self._on_regions(generation, regions),
            self._on_error,
        )

    def _on_error(self, error: StorageError) -> None:
        """Report a read or a write which failed (GUI thread).

        Args:
            error (StorageError): The error.
        """
        if sip.isdeleted(self):
            self.logger.warning("Workload cost view closed before its error was shown: %s", error)
            return
        self.logger.error("The workload costs cannot be read or written: %s", error)
        self.caption.setText(f"The workload costs cannot be read or written: {error}")
        self.compute_button.setEnabled(True)

    async def _profiles_job(self, storage: Storage) -> List[UsageProfile]:
        """Write the default profiles missing, then read every profile (storage thread).

        Args:
            storage (Storage): The open storage.

        Returns:
            List[UsageProfile]: The stored profiles.

        Raises:
            StorageError: If they cannot be read or written.
        """
        seeded = await UsageProfileSeeder(storage, logger=self.logger).seed()
        if seeded:
            self.logger.info("%d default usage profiles written.", seeded)
        return await storage.usage_profiles.list()

    def _on_profiles(self, chosen: str, profiles: List[UsageProfile]) -> None:
        """List the profiles read, keeping the one chosen (GUI thread).

        Args:
            chosen (str): The profile to choose, if it still exists.
            profiles (List[UsageProfile]): The stored profiles.
        """
        if sip.isdeleted(self):
            self.logger.debug("Workload cost view closed before its %d profiles were listed.", len(profiles))
            return
        self.profiles = {profile.name: profile for profile in profiles}
        self.profile_box.blockSignals(True)
        self.profile_box.clear()
        for profile in profiles:
            self.profile_box.addItem(profile.name, profile.name)
            self.profile_box.setItemData(self.profile_box.count() - 1, profile.description, Qt.ItemDataRole.ToolTipRole)
        self.profile_box.setCurrentIndex(max(self.profile_box.findData(chosen), 0))
        self.profile_box.blockSignals(False)
        for button in (self.edit_button, self.delete_button, self.compute_button):
            button.setEnabled(bool(profiles))
        if not profiles:
            self.logger.warning("No usage profile is stored.")
            self.caption.setText("No usage profile: create one (New\u2026).")
        self.logger.debug("%d usage profiles listed.", len(profiles))

    def _on_quotes(self, generation: int, name: str, quotes: List[PriceQuote]) -> None:
        """Show the costs of a profile, cheapest first (GUI thread).

        Args:
            generation (int): The read: an outdated one is dropped.
            name (str): The profile.
            quotes (List[PriceQuote]): One cost per provider.
        """
        if sip.isdeleted(self) or generation != self.generation:
            self.logger.debug("Outdated workload costs of read %d dropped.", generation)
            return
        self.compute_button.setEnabled(True)
        ordered = sorted(quotes, key=lambda quote: (quote.monthly_total is None, quote.monthly_total or 0))
        self.quotes.set_rows([quote.model_dump(mode="json") for quote in ordered])
        self.items.set_rows([])
        priced = [quote for quote in ordered if quote.monthly_total is not None]
        if not priced:
            self.logger.warning("No provider prices every item of the profile %s.", name)
            self.caption.setText(f"{name}: no provider prices every item (select a line to see the items missing).")
            return
        cheapest = priced[0]
        self.caption.setText(
            f"{name}: {len(priced)} of {len(ordered)} providers price every item, the cheapest "
            f"{self.layouts.cell(cheapest.model_dump(mode='json'), 'monthly_total')} {cheapest.currency} a month "
            f"at {cheapest.provider.value}. Select a line to see the cost of each item."
        )
        self.logger.debug("Workload costs of %s shown: %d providers.", name, len(ordered))

    def _on_quote_selected(self) -> None:
        """Show the cost of each item of the selected provider."""
        quote = self.quotes.selected()
        breakdown = quote.get("breakdown") if quote is not None else None
        rows = [item for item in breakdown if isinstance(item, dict)] if isinstance(breakdown, list) else []
        self.items.set_rows(rows)
        self.logger.debug("%d items of the selected cost shown.", len(rows))

    def _on_written(self, chosen: str, message: str) -> None:
        """Report a change of a profile, and read the profiles again (GUI thread).

        Args:
            chosen (str): The profile to choose once read.
            message (str): What was written.
        """
        if sip.isdeleted(self):
            self.logger.debug("Workload cost view closed before its change was shown: %s", message)
            return
        self.logger.info("Usage profile change written: %s", message)
        self.caption.setText(message)
        self.quotes.set_rows([])
        self.items.set_rows([])
        self.edited.emit(message)
        self.loop.submit(self._profiles_job, lambda profiles: self._on_profiles(chosen, profiles), self._on_error)

    def _on_catalog_changed(self, profiles: List[UsageProfile]) -> None:
        """List the profiles of the window's catalog once they changed elsewhere (GUI thread).

        Args:
            profiles (List[UsageProfile]): The profiles read by the catalog.
        """
        if sip.isdeleted(self):
            self.logger.debug("Workload cost view closed before the profiles changed.")
            return
        self.logger.debug("The usage profiles changed elsewhere: %d listed.", len(profiles))
        self._on_profiles(str(self.profile_box.currentData() or ""), profiles)

    ############################
    # Publicly Exposed Methods #
    ############################

    def load(self) -> None:
        """Read the profiles (the default ones written first when missing), and the regions of the providers."""
        chosen = str(self.profile_box.currentData() or "")
        self.logger.debug("Reading the usage profiles.")
        if not self.loaded:
            self.loaded = True
            self._read_regions()
        self.loop.submit(self._profiles_job, lambda profiles: self._on_profiles(chosen, profiles), self._on_error)

    def follow(self, catalog: ProfileCatalog) -> None:
        """Follow the profiles changed elsewhere (Usage profiles menu) and read them again after a change made here.

        Args:
            catalog (ProfileCatalog): The stored profiles, shared by the window.
        """
        catalog.changed.connect(lambda: self._on_catalog_changed(catalog.profiles))
        self.edited.connect(lambda message: catalog.reload())
        self.logger.debug("Workload cost view following the usage profile catalog.")

    def set_providers(self, providers: Sequence[CloudProvider]) -> None:
        """Choose the providers costed (the columns of the diagram).

        Args:
            providers (Sequence[CloudProvider]): The providers.
        """
        changed = list(providers) != self.providers
        self.providers = list(providers)
        self.logger.debug("Workload costs at %d providers.", len(self.providers))
        if changed and self.loaded:
            self._read_regions()

    def compute(self) -> None:
        """Cost the profile chosen at the providers (from the cache when current)."""
        profile = self._profile()
        if profile is None or not self.providers:
            self.logger.warning("No profile or no provider column: nothing to cost.")
            self.caption.setText("Pick a usage profile and at least one provider column.")
            return
        self.generation += 1
        generation, providers, free = self.generation, list(self.providers), self.free_box.isChecked()
        currency, region, commitment = self.CURRENCY, self._region(), self._commitment()
        self.compute_button.setEnabled(False)
        self.caption.setText(f"{profile.name}: costing at {len(providers)} providers\u2026")
        self.logger.info(
            "Costing the usage profile %s at %d providers (region %s, commitment %s).",
            profile.name,
            len(providers),
            region or "cheapest",
            commitment.value if commitment else "the items' own",
        )
        self.loop.submit(
            lambda storage: WorkloadCoster(storage, self.logger).quotes(
                profile, providers, free, currency, region=region, commitment=commitment
            ),
            lambda quotes: self._on_quotes(generation, profile.name, quotes),
            self._on_error,
        )

    def add_profile(self) -> None:
        """Create a profile from a form."""
        table = StorageTable.USAGE_PROFILES
        dialog = self.EDITOR(
            "New usage profile",
            self.layouts.MODELS[table],
            self.layouts.template(table),
            self.logger,
            self.layouts.HIDDEN[table],
            self.layouts.JSON_FIELDS[table],
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_values is None:
            self.logger.debug("New usage profile cancelled.")
            return
        values = dialog.result_values
        name = str(values.get("name"))
        self.loop.submit(
            lambda storage: self.edits.save(storage, table, values, None),
            lambda message: self._on_written(name, message),
            self._on_error,
        )

    def edit_profile(self) -> None:
        """Change the profile chosen from a form."""
        profile = self._profile()
        if profile is None:
            self.logger.warning("No usage profile chosen to edit.")
            return
        table = StorageTable.USAGE_PROFILES
        original = profile.model_dump(mode="json")
        dialog = self.EDITOR(
            f"Edit: {profile.name}",
            self.layouts.MODELS[table],
            original,
            self.logger,
            self.layouts.HIDDEN[table],
            self.layouts.JSON_FIELDS[table],
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or dialog.result_values is None:
            self.logger.debug("Edit of the usage profile %s cancelled.", profile.name)
            return
        values = dialog.result_values
        name = str(values.get("name"))
        self.loop.submit(
            lambda storage: self.edits.save(storage, table, values, original),
            lambda message: self._on_written(name, message),
            self._on_error,
        )

    def delete_profile(self) -> None:
        """Delete the profile chosen, once confirmed."""
        profile = self._profile()
        if profile is None:
            self.logger.warning("No usage profile chosen to delete.")
            return
        answer = QMessageBox.question(self, "Delete the profile", f"Delete the usage profile {profile.name}?")
        if answer != QMessageBox.StandardButton.Yes:
            self.logger.debug("Deletion of the usage profile %s cancelled.", profile.name)
            return
        row = profile.model_dump(mode="json")
        self.logger.info("Deleting the usage profile %s.", profile.name)
        self.loop.submit(
            lambda storage: self.edits.remove(storage, StorageTable.USAGE_PROFILES, row),
            lambda message: self._on_written("", message),
            self._on_error,
        )
