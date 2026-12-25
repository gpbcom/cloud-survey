from __future__ import annotations

# Standard Library Imports.
from functools import partial
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence

# Third Party Imports.
from pydantic import ValidationError
from PyQt6 import sip
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

# First Party Imports.
from analytics.pricing.costing.assumptions_store import AssumptionsStore
from analytics.pricing.costing.usage_quantifier import UsageQuantifier
from analytics.pricing.costing.workload_calculator import WorkloadCalculator
from gui.analysis.prices.assumptions.billing_rules_table import BillingRulesTable
from gui.analysis.prices.assumptions.form import AssumptionsForm
from gui.analysis.prices.assumptions.item_usage_table import ItemUsageTable
from gui.analysis.prices.levers.discounts_table import DiscountsTable
from gui.analysis.prices.levers.sustained_use_table import SustainedUseTable
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.enums import CloudProvider, CompanySegment
from models.cloud.prices.profiles.usage_assumptions import UsageAssumptions
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.assumptions.assumption_set import AssumptionSet
from storage.exception import StorageError
from storage.storage import Storage


class AssumptionsDialog(QDialog):
    """The usage assumptions panel: the defaults, the stages, the profiles and items, the billing rules, the levers.

    Attributes:
        saved (pyqtSignal): Emitted once the assumptions (and the profiles changed) are saved.
        loop (StorageLoop): Runs the database writes off the GUI thread.
        assumptions (AssumptionSet): The assumptions edited.
        profiles (Dict[str, UsageProfile]): The use-case profiles, by name (edited in place).
        calculator (WorkloadCalculator): Previews the quantities billed under the assumptions edited.
        defaults_form (AssumptionsForm): The global defaults.
        stage_box (QComboBox): The company stage edited.
        stage_form (AssumptionsForm): Its assumptions.
        stages (Dict[CompanySegment, UsageAssumptions]): The assumptions of each stage edited.
        profile_box (QComboBox): The profile edited.
        profile_form (AssumptionsForm): Its own assumptions.
        items (ItemUsageTable): Its items and their drivers.
        item_form (AssumptionsForm): The own assumptions of the item selected.
        preview_box (QComboBox): The provider whose billing rules the preview applies.
        preview (QLabel): The quantity billed of each item under the assumptions edited.
        rules (BillingRulesTable): The billing rules.
        discounts (DiscountsTable): The discounts negotiated with the providers (lever `negotiated`).
        sustained (SustainedUseTable): The providers' sustained-use rules (lever `sustained-use`).
        status (QLabel): What the last save or check said.
        changed_profiles (Dict[str, UsageProfile]): The profiles changed, saved with the assumptions.
        logger (Logger): The dialog logger.

    Notes:
        - Every level shows, greyed beside each assumption, the value it keeps from the level below: the defaults,
          then the stage, then the profile, then the item.
        - Everything is saved in the database (the assumptions in `usage_assumptions`, the profiles in
          `usage_profiles`), never in a file. Restore defaults writes the shipped assumptions back.
    """

    saved = pyqtSignal()

    def __init__(
        self,
        loop: StorageLoop,
        assumptions: AssumptionSet,
        profiles: Sequence[UsageProfile],
        quantifier: UsageQuantifier,
        parent: Optional[QWidget] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the panel on the assumptions in force.

        Args:
            loop (StorageLoop): Runs the database writes off the GUI thread.
            assumptions (AssumptionSet): The assumptions in force.
            profiles (Sequence[UsageProfile]): The use-case profiles.
            quantifier (UsageQuantifier): Turns the drivers into quantities billed (the preview).
            parent (Optional[QWidget]): The parent window.
            logger (Optional[Logger]): The dialog logger.
        """
        super().__init__(parent)
        self.logger = logger if logger else getLogger(__name__)
        self.setWindowTitle("Usage assumptions")
        self.resize(1080, 760)
        self.loop, self.assumptions = loop, assumptions
        self.profiles = {profile.name: profile for profile in profiles}
        self.changed_profiles: Dict[str, UsageProfile] = {}
        self.calculator = WorkloadCalculator(assumptions, quantifier)
        self.stages: Dict[CompanySegment, UsageAssumptions] = dict(assumptions.stages)
        self.defaults_form = AssumptionsForm(inheritable=False)
        self.stage_box = QComboBox()
        for segment in CompanySegment:
            self.stage_box.addItem(segment.value, segment.value)
        self.stage_form = AssumptionsForm()
        self.profile_box = QComboBox()
        for name, profile in sorted(self.profiles.items()):
            self.profile_box.addItem(f"{name} · {profile.segment.value if profile.segment else 'no stage'}", name)
        self.profile_form = AssumptionsForm()
        self.items = ItemUsageTable()
        self.item_form = AssumptionsForm()
        self.preview_box = QComboBox()
        for provider in CloudProvider:
            self.preview_box.addItem(provider.value, provider.value)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.rules = BillingRulesTable()
        self.discounts = DiscountsTable()
        self.sustained = SustainedUseTable()
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.current_stage: CompanySegment = CompanySegment(str(self.stage_box.currentData()))
        self.current_profile: str = str(self.profile_box.currentData() or "")
        self.current_row: int = -1
        tabs = QTabWidget()
        tabs.addTab(
            self._page("Every workload, unless a stage, profile or item sets otherwise.", [self.defaults_form]),
            "Global defaults",
        )
        tabs.addTab(
            self._page("The assumptions of a company stage, over the defaults.", [self.stage_box, self.stage_form]),
            "Company stages",
        )
        tabs.addTab(self._profiles_page(), "Use-case profiles and items")
        tabs.addTab(self._rules_page(), "Billing rules")
        tabs.addTab(self._levers_page(), "FinOps levers")
        restore = QPushButton("Restore defaults")
        restore.setToolTip("Write the shipped assumptions (conf/prices/usage-assumptions.yaml) back to the database")
        save = QPushButton("Save")
        save.setObjectName("primary")
        close = QPushButton("Close")
        buttons = QHBoxLayout()
        buttons.addWidget(self.status, 1)
        buttons.addWidget(restore)
        buttons.addWidget(save)
        buttons.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(tabs, 1)
        layout.addLayout(buttons)
        self._show_all()
        self.stage_box.currentIndexChanged.connect(self._on_stage)
        self.profile_box.currentIndexChanged.connect(self._on_profile)
        self.items.itemSelectionChanged.connect(self._on_item)
        for form in (self.defaults_form, self.stage_form, self.profile_form, self.item_form):
            form.changed.connect(self._refresh_preview)
        self.items.changed.connect(self._refresh_preview)
        self.preview_box.currentIndexChanged.connect(self._refresh_preview)
        restore.clicked.connect(self._restore)
        save.clicked.connect(self._save)
        close.clicked.connect(self.reject)
        self.logger.debug("Usage assumptions panel built: %d profiles.", len(self.profiles))

    ############################
    # Internal Helpers Methods #
    ############################

    def _page(self, text: str, widgets: Sequence[QWidget]) -> QWidget:
        """Build a page of a text and widgets.

        Args:
            text (str): What the page sets.
            widgets (Sequence[QWidget]): Its widgets.

        Returns:
            QWidget: The page.
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        note = QLabel(text)
        note.setObjectName("muted")
        layout.addWidget(note)
        for widget in widgets:
            layout.addWidget(widget)
        layout.addStretch(1)
        return page

    def _profiles_page(self) -> QWidget:
        """Build the page of the profiles: their own assumptions, their items and the item selected's.

        Returns:
            QWidget: The page.
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addWidget(self.profile_box)
        forms = QHBoxLayout()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(QLabel("<b>The profile's own assumptions</b> (over its stage's)"))
        left.addWidget(self.profile_form)
        right.addWidget(QLabel("<b>The item selected's own assumptions</b> (over its profile's)"))
        right.addWidget(self.item_form)
        forms.addLayout(left)
        forms.addLayout(right)
        preview = QHBoxLayout()
        preview.addWidget(QLabel("Billed a month at"))
        preview.addWidget(self.preview_box)
        preview.addStretch(1)
        layout.addWidget(self.items, 1)
        layout.addLayout(forms)
        layout.addLayout(preview)
        layout.addWidget(self.preview)
        return page

    def _rules_page(self) -> QWidget:
        """Build the page of the billing rules.

        Returns:
            QWidget: The page.
        """
        add, remove = QPushButton("Add a rule"), QPushButton("Remove the rules selected")
        add.clicked.connect(lambda: self.rules.add_rule())
        remove.clicked.connect(self.rules.remove_selected)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        page = self._page(
            "How each provider bills the time of a run: the first rule matching an item at a provider wins.",
            [self.rules],
        )
        layout = page.layout()
        if isinstance(layout, QVBoxLayout):
            layout.insertLayout(1, row)
        return page

    def _levers_page(self) -> QWidget:
        """Build the page of the FinOps levers set by hand: the negotiated discounts and the sustained-use rules.

        Returns:
            QWidget: The page.
        """
        page = QWidget()
        layout = QVBoxLayout(page)
        for text, table in (
            (
                "Negotiated discounts (not public, off until applied): a percent off a provider's list prices.",
                self.discounts,
            ),
            (
                "Sustained-use discounts: the share billed in each slice of the month a machine runs (Google).",
                self.sustained,
            ),
        ):
            note = QLabel(text)
            note.setObjectName("muted")
            add, remove = QPushButton("Add"), QPushButton("Remove the rows selected")
            add.clicked.connect(table.add_discount if isinstance(table, DiscountsTable) else table.add_rule)
            remove.clicked.connect(table.remove_selected)
            row = QHBoxLayout()
            row.addWidget(note, 1)
            row.addWidget(add)
            row.addWidget(remove)
            layout.addLayout(row)
            layout.addWidget(table, 1)
        flags = QLabel(
            "The flags that open spot, office hours and own licences to an item (interruptible, scheduled, own "
            "licences) are set with the other assumptions, at any level."
        )
        flags.setObjectName("muted")
        flags.setWordWrap(True)
        layout.addWidget(flags)
        return page

    def _defaults(self) -> UsageAssumptions:
        """Get the global defaults edited.

        Returns:
            UsageAssumptions: The defaults.
        """
        return self.defaults_form.values()

    def _show_stage(self) -> None:
        """Show the stage picked over the defaults."""
        self.stage_form.set_values(self.stages.get(self.current_stage), self._defaults())

    def _profile_below(self, profile: UsageProfile) -> UsageAssumptions:
        """Get the assumptions under a profile: its stage's over the defaults.

        Args:
            profile (UsageProfile): The profile.

        Returns:
            UsageAssumptions: The assumptions layered below it.
        """
        stage = self.stages.get(profile.segment) if profile.segment else None
        return stage.over(self._defaults()) if stage else self._defaults()

    def _edited(self) -> AssumptionSet:
        """Gather the assumptions edited.

        Returns:
            AssumptionSet: The assumptions.

        Raises:
            ValidationError: If a billing rule, a discount or a sustained-use rule is invalid.
        """
        self.stages[self.current_stage] = self.stage_form.values()
        stages = {segment: level for segment, level in self.stages.items() if level.set_names()}
        return AssumptionSet(
            defaults=self._defaults(),
            stages=stages,
            billing=self.rules.rules(),
            discounts=self.discounts.discounts(),
            sustained_use=self.sustained.rules(),
        )

    def _refresh_preview(self) -> None:
        """Preview the quantity billed of each item of the profile edited, at the provider picked."""
        profile = self.profiles.get(self.current_profile)
        if profile is None:
            self.preview.setText("No profile.")
            return
        try:
            assumptions = self._edited()
        except ValidationError as e:
            self.preview.setText(f"A billing rule is invalid: {e.errors()[0]['msg']}")
            return
        if 0 <= self.current_row < self.items.rowCount():
            self.items.set_own(self.current_row, self.item_form.values())
        own = self.profile_form.values()
        edited = profile.model_copy(
            update={"assumptions": own if own.set_names() else None, "items": self.items.usage_items()}
        )
        self.calculator.assumptions = assumptions
        provider = CloudProvider(str(self.preview_box.currentData()))
        bills = self.calculator.bill(edited, provider)
        lines = [
            f"<b>{item.label}</b>: {quantity:,.2f} {item.unit.value}{f' <i>({note})</i>' if note else ''}"
            for item, quantity, note in bills
        ]
        self.preview.setText("<br>".join(lines) or "The profile has no item.")

    def _show_profile(self) -> None:
        """Show the profile picked."""
        profile = self.profiles.get(self.current_profile)
        self.items.set_profile(profile)
        self.current_row = -1
        if profile is not None:
            self.profile_form.set_values(profile.assumptions, self._profile_below(profile))
        self.item_form.setEnabled(False)
        self._refresh_preview()

    def _show_all(self) -> None:
        """Show the assumptions edited in every form."""
        self.defaults_form.set_values(self.assumptions.defaults, UsageAssumptions())
        self.rules.set_rules(self.assumptions.billing)
        self.discounts.set_discounts(self.assumptions.discounts)
        self.sustained.set_rules(self.assumptions.sustained_use)
        self._show_stage()
        self._show_profile()

    def _on_stage(self) -> None:
        """Keep the stage edited, then show the stage picked."""
        self.stages[self.current_stage] = self.stage_form.values()
        self.current_stage = CompanySegment(str(self.stage_box.currentData()))
        self._show_stage()

    def _keep_profile(self) -> None:
        """Keep the profile edited (its own assumptions and its items)."""
        profile = self.profiles.get(self.current_profile)
        if profile is None:
            return
        if 0 <= self.current_row < self.items.rowCount():
            self.items.set_own(self.current_row, self.item_form.values())
        own = self.profile_form.values()
        edited = profile.model_copy(
            update={"assumptions": own if own.set_names() else None, "items": self.items.usage_items(), "edited": True}
        )
        if edited.assumptions != profile.assumptions or edited.items != profile.items:
            self.profiles[profile.name] = edited
            self.changed_profiles[profile.name] = edited
            self.logger.debug("Profile %s changed in the panel.", profile.name)

    def _on_profile(self) -> None:
        """Keep the profile edited, then show the profile picked."""
        self._keep_profile()
        self.current_profile = str(self.profile_box.currentData() or "")
        self._show_profile()

    def _on_item(self) -> None:
        """Keep the item edited's own assumptions, then show the item selected's."""
        profile = self.profiles.get(self.current_profile)
        if profile is None:
            return
        if 0 <= self.current_row < self.items.rowCount():
            self.items.set_own(self.current_row, self.item_form.values())
        rows = {index.row() for index in self.items.selectedIndexes()}
        self.current_row = min(rows) if rows else -1
        self.item_form.setEnabled(self.current_row >= 0)
        if self.current_row >= 0:
            below = self.profile_form.values().over(self._profile_below(profile))
            self.item_form.set_values(self.items.own.get(self.current_row), below)
        self._refresh_preview()

    def _on_error(self, error: StorageError) -> None:
        """Say that the database could not be written.

        Args:
            error (StorageError): What went wrong.
        """
        if sip.isdeleted(self):
            return
        self.logger.error("The usage assumptions cannot be written: %s", error)
        self.status.setText(f"Not saved: {error}")

    def _on_saved(self, written: int) -> None:
        """Say that the assumptions are saved.

        Args:
            written (int): The profiles written.
        """
        if sip.isdeleted(self):
            return
        self.changed_profiles.clear()
        self.status.setText(f"Saved in the database ({written} profiles updated). Compare again to apply them.")
        self.logger.info("Usage assumptions saved, %d profiles updated.", written)
        self.saved.emit()

    def _save(self) -> None:
        """Save the assumptions and the profiles changed, in the background."""
        self._keep_profile()
        try:
            assumptions = self._edited()
        except ValidationError as e:
            self.status.setText(
                f"Not saved: a billing rule, discount or sustained-use rule is invalid ({e.errors()[0]['msg']})."
            )
            self.logger.warning(
                "Usage assumptions not saved: a billing rule, discount or sustained-use rule is invalid."
            )
            return
        profiles = list(self.changed_profiles.values())
        self.status.setText("Saving…")
        self.logger.info("Saving the usage assumptions and %d profiles.", len(profiles))
        self.loop.submit(partial(self._write, assumptions, profiles), self._on_saved, self._on_error)

    def _on_restored(self, assumptions: AssumptionSet) -> None:
        """Show the shipped assumptions restored.

        Args:
            assumptions (AssumptionSet): The shipped assumptions.
        """
        if sip.isdeleted(self):
            return
        self.assumptions = assumptions
        self.stages = dict(assumptions.stages)
        self._show_all()
        self.status.setText("The shipped assumptions are restored (the profiles' own are kept).")
        self.logger.info("Shipped usage assumptions restored in the panel.")
        self.saved.emit()

    def _restore(self) -> None:
        """Write the shipped assumptions back, in the background."""
        self.status.setText("Restoring the shipped assumptions…")
        self.loop.submit(self._restore_shipped, self._on_restored, self._on_error)

    async def _write(self, assumptions: AssumptionSet, profiles: List[UsageProfile], storage: Storage) -> int:
        """Write the assumptions and the profiles changed (in the storage thread).

        Args:
            assumptions (AssumptionSet): The assumptions.
            profiles (List[UsageProfile]): The profiles changed.
            storage (Storage): The open storage.

        Returns:
            int: The profiles written.

        Raises:
            StorageError: If they cannot be written.
        """
        await AssumptionsStore(storage).save(assumptions)
        written = 0
        for profile in profiles:
            written += 1 if await storage.usage_profiles.update(profile) else 0
        return written

    async def _restore_shipped(self, storage: Storage) -> AssumptionSet:
        """Restore the shipped assumptions (in the storage thread).

        Args:
            storage (Storage): The open storage.

        Returns:
            AssumptionSet: The shipped assumptions, now in force.

        Raises:
            StorageError: If they cannot be written.
        """
        store = AssumptionsStore(storage)
        await store.restore()
        return store.defaults()

    ############################
    # Publicly Exposed Methods #
    ############################

    def edited_items(self, name: str) -> List[UsageItem]:
        """Get the items of a profile as edited.

        Args:
            name (str): The profile.

        Returns:
            List[UsageItem]: Its items, empty for an unknown profile.
        """
        profile = self.profiles.get(name)
        return list(profile.items) if profile else []
