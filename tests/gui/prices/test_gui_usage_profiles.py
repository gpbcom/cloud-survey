from __future__ import annotations

from decimal import Decimal
from logging import Logger
from pathlib import Path
from typing import ClassVar, Dict, List, Optional, Tuple

import pytest
from pydantic import JsonValue
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QDialog, QMenu, QMessageBox, QWidget
from pytestqt.qtbot import QtBot

from gui.correspondence.prices.concept.workload_cost_view import WorkloadCostView
from gui.prices.profiles.profile_catalog import ProfileCatalog
from gui.prices.profiles.usage_profile_dialog import UsageProfileDialog
from gui.prices.profiles.usage_profile_menu import UsageProfileMenu
from gui.storage_bridge.storage_loop import StorageLoop
from models.cloud.enums import CloudProvider, CompanySegment, PriceModel, PriceOrigin, PriceUnit
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.storage import Storage

pytestmark = pytest.mark.db

SHIPPED = """
profiles:
  - name: Startup MVP
    segment: startup
    employees: 1-10
    description: One server and a database.
    items:
      - {label: Server, concept: Virtual machines, unit: hour, quantity: 730, minimums: {vcpu: 2}, os: Linux}
  - name: SME web shop
    segment: sme
    employees: 10-50
    description: A web shop.
    items:
      - {label: Images, concept: Object storage, unit: gib-month, quantity: 50}
operating_systems: [Linux, Windows]
families: [Compute Instance]
"""
WAIT = 10_000


class FakeDialog:
    """The profile form, recording how it was opened and never shown."""

    opened: ClassVar[List[Tuple[Optional[str], bool]]] = []

    def __init__(
        self,
        catalog: ProfileCatalog,
        profile: Optional[UsageProfile] = None,
        duplicate: bool = False,
        logger: Optional[Logger] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        FakeDialog.opened.append((profile.name if profile is not None else None, duplicate))
        self.message = ""

    def exec(self) -> int:
        return 0


class Answers:
    """Answers every confirmation, recording what it asked."""

    def __init__(self, answer: QMessageBox.StandardButton) -> None:
        self.answer = answer
        self.asked: List[str] = []

    def __call__(self, parent: Optional[QWidget], title: str, text: str) -> QMessageBox.StandardButton:
        self.asked.append(text)
        return self.answer


@pytest.fixture
async def catalog(storage: Storage, gui_loop: StorageLoop, tmp_path: Path, qtbot: QtBot) -> ProfileCatalog:
    path = tmp_path / "usage-profiles.yaml"
    path.write_text(SHIPPED, encoding="utf-8")
    await storage.correspondences.create("Virtual machines", None, [])
    await storage.correspondences.create("Object storage", None, [])
    await storage.usage_profiles.create(UsageProfile(name="Mine", description="My own.", edited=True))
    shared = ProfileCatalog(gui_loop, path)
    with qtbot.waitSignal(shared.changed, timeout=WAIT):
        shared.seed()
    return shared


def texts(menu: QMenu) -> List[str]:
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def submenu(menu: QMenu, text: str) -> QMenu:
    action = next(action for action in menu.actions() if action.text() == text)
    found = action.menu()
    assert isinstance(found, QMenu)
    return found


def entry(menu: QMenu, text: str) -> QAction:
    return next(action for action in menu.actions() if action.text() == text)


def dialog_for(
    catalog: ProfileCatalog, qtbot: QtBot, name: Optional[str] = None, duplicate: bool = False
) -> UsageProfileDialog:
    dialog = UsageProfileDialog(catalog, catalog.find(name) if name else None, duplicate)
    qtbot.addWidget(dialog)
    return dialog


def save(dialog: UsageProfileDialog, catalog: ProfileCatalog, qtbot: QtBot) -> None:
    with qtbot.waitSignal(catalog.changed, timeout=WAIT):
        dialog.accept()
    qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted, timeout=WAIT)


class TestProfileCatalog:
    async def test_the_shipped_profiles_are_written_then_read(self, catalog: ProfileCatalog, storage: Storage) -> None:
        assert [profile.name for profile in catalog.profiles] == ["Mine", "SME web shop", "Startup MVP"]
        assert catalog.concepts == ["Object storage", "Virtual machines"]
        assert catalog.operating_systems == ["Linux", "Windows"]
        assert catalog.families == ["Compute Instance"]
        assert [title for title, _ in catalog.by_segment()] == ["Startups", "Small and medium businesses", "Other"]
        shipped = await storage.usage_profiles.read("Startup MVP")
        assert shipped is not None
        assert shipped.origin is PriceOrigin.CRAWLER

    async def test_a_widget_follows_the_changes(
        self, catalog: ProfileCatalog, gui_loop: StorageLoop, storage: Storage, qtbot: QtBot
    ) -> None:
        view = WorkloadCostView(gui_loop)
        qtbot.addWidget(view)
        view.follow(catalog)
        await storage.usage_profiles.create(UsageProfile(name="Added"))

        with qtbot.waitSignal(catalog.changed, timeout=WAIT):
            catalog.reload()

        assert [view.profile_box.itemText(index) for index in range(view.profile_box.count())] == [
            "Added",
            "Mine",
            "SME web shop",
            "Startup MVP",
        ]


class TestUsageProfileMenu:
    async def test_the_profiles_are_grouped_by_segment(self, catalog: ProfileCatalog, qtbot: QtBot) -> None:
        menu = UsageProfileMenu(catalog)

        assert texts(menu) == [
            "New profile…",
            "Startups  (1)",
            "Small and medium businesses  (1)",
            "Other  (1)",
            "Restore default profiles…",
        ]
        other = submenu(menu, "Other  (1)")
        assert texts(other) == ["Mine  ✎"], "an edited profile is marked"
        startups = submenu(menu, "Startups  (1)")
        mvp = entry(startups, "Startup MVP")
        assert mvp.toolTip() == "One server and a database. 1-10 employees."
        assert texts(submenu(startups, "Startup MVP")) == ["View / edit…", "Duplicate…", "Delete…"]

    async def test_the_entries_open_the_form(
        self, catalog: ProfileCatalog, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(UsageProfileMenu, "DIALOG", FakeDialog)
        FakeDialog.opened = []
        menu = UsageProfileMenu(catalog)
        profile = submenu(submenu(menu, "Startups  (1)"), "Startup MVP")

        entry(menu, "New profile…").trigger()
        entry(profile, "View / edit…").trigger()
        entry(profile, "Duplicate…").trigger()

        assert FakeDialog.opened == [(None, False), ("Startup MVP", False), ("Startup MVP", True)]

    async def test_a_shipped_profile_deleted_comes_back_with_the_defaults(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        questions = Answers(QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "question", questions)
        menu = UsageProfileMenu(catalog)

        with qtbot.waitSignal(catalog.changed, timeout=WAIT):
            entry(submenu(submenu(menu, "Startups  (1)"), "Startup MVP"), "Delete…").trigger()

        assert "Restore default profiles… brings it back" in questions.asked[0]
        assert catalog.find("Startup MVP") is None
        assert "Startups  (1)" not in texts(menu), "the menu is built again"
        assert await storage.usage_profiles.removed() == ["Startup MVP"]

        with qtbot.waitSignal(catalog.changed, timeout=WAIT):
            entry(menu, "Restore default profiles…").trigger()

        assert catalog.find("Startup MVP") is not None
        assert "Startups  (1)" in texts(menu)

    async def test_a_profile_of_a_person_is_deleted_for_good(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        questions = Answers(QMessageBox.StandardButton.Yes)
        monkeypatch.setattr(QMessageBox, "question", questions)
        menu = UsageProfileMenu(catalog)

        with qtbot.waitSignal(catalog.changed, timeout=WAIT):
            entry(submenu(submenu(menu, "Other  (1)"), "Mine  ✎"), "Delete…").trigger()

        assert "cannot be brought back" in questions.asked[0]
        assert await storage.usage_profiles.read("Mine") is None
        assert await storage.usage_profiles.removed() == []

    async def test_a_deletion_not_confirmed_changes_nothing(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
        menu = UsageProfileMenu(catalog)

        entry(submenu(submenu(menu, "Other  (1)"), "Mine  ✎"), "Delete…").trigger()
        entry(menu, "Restore default profiles…").trigger()

        assert await storage.usage_profiles.read("Mine") is not None
        assert len(catalog.profiles) == 3


class TestUsageProfileDialog:
    async def test_a_new_profile_is_written(self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot) -> None:
        dialog = dialog_for(catalog, qtbot)
        assert dialog.windowTitle() == "New usage profile"
        dialog.name_edit.setText("  Office   servers ")
        dialog.segment_box.setCurrentIndex(dialog.segment_box.findData(CompanySegment.MID_MARKET.value))
        dialog.employees_edit.setText("250-1000")
        dialog.description_edit.setPlainText("Two Windows servers.")
        (row,) = dialog.items.rows
        row.label.setText("Servers")
        row.concept.set_concept("Virtual machines")
        row.quantity.setValue(1460)
        row.vcpu.setValue(4)
        row.memory.setValue(15.5)
        row.os.setCurrentIndex(row.os.findData("Windows"))
        row.model.setCurrentIndex(row.model.findData(PriceModel.RESERVED.value))

        save(dialog, catalog, qtbot)

        created = await storage.usage_profiles.read("Office servers")
        assert created is not None
        assert (created.segment, created.employees, created.origin, created.edited) == (
            CompanySegment.MID_MARKET,
            "250-1000",
            PriceOrigin.USER,
            True,
        )
        (item,) = created.items
        assert (item.concept, item.unit, item.quantity, item.os, item.model) == (
            "Virtual machines",
            PriceUnit.HOUR,
            Decimal(1460),
            "Windows",
            PriceModel.RESERVED,
        )
        assert item.minimums == {"vcpu": Decimal(4), "memory_gib": Decimal("15.5")}
        assert dialog.message == "Usage profile created: Office servers."
        assert catalog.find("Office servers") is not None

    async def test_a_shipped_profile_changed_keeps_its_origin_and_loses_its_costs(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot
    ) -> None:
        await storage.price_quotes.create(
            PriceQuote(profile="Startup MVP", provider=CloudProvider.AWS, region="us-east-1", currency="USD")
        )
        dialog = dialog_for(catalog, qtbot, "Startup MVP")
        assert dialog.windowTitle() == "Usage profile: Startup MVP"
        assert dialog.items.rows[0].vcpu.value() == 2
        assert dialog.items.rows[0].os.currentData() == "Linux"
        dialog.items.add_item()
        added = dialog.items.rows[1]
        added.label.setText("Uploads")
        added.concept.set_concept("Object storage")
        added.unit.setCurrentIndex(added.unit.findData(PriceUnit.GIB_MONTH.value))
        added.quantity.setValue(100)

        save(dialog, catalog, qtbot)

        changed = await storage.usage_profiles.read("Startup MVP")
        assert changed is not None
        assert (changed.origin, changed.edited, len(changed.items)) == (PriceOrigin.CRAWLER, True, 2)
        assert await storage.price_quotes.list() == []
        assert dialog.message == "Usage profile changed: Startup MVP."

    async def test_a_renamed_profile_replaces_the_former_one(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot
    ) -> None:
        dialog = dialog_for(catalog, qtbot, "Startup MVP")
        dialog.name_edit.setText("Startup MVP v2")

        save(dialog, catalog, qtbot)

        renamed = await storage.usage_profiles.read("Startup MVP v2")
        assert renamed is not None
        assert renamed.origin is PriceOrigin.USER, "a renamed profile is no longer the shipped one"
        assert await storage.usage_profiles.read("Startup MVP") is None
        assert await storage.usage_profiles.removed() == ["Startup MVP"]

    async def test_a_duplicate_is_a_new_profile_of_a_person(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot
    ) -> None:
        dialog = dialog_for(catalog, qtbot, "SME web shop", duplicate=True)
        assert dialog.windowTitle() == "Duplicate: SME web shop"
        assert dialog.name_edit.text() == "SME web shop (copy)"

        save(dialog, catalog, qtbot)

        copy = await storage.usage_profiles.read("SME web shop (copy)")
        original = await storage.usage_profiles.read("SME web shop")
        assert copy is not None
        assert original is not None
        assert copy.origin is PriceOrigin.USER
        assert copy.items == original.items
        assert copy.segment is CompanySegment.SME
        assert dialog_for(catalog, qtbot, "SME web shop", True).name_edit.text() == "SME web shop (copy 2)"

    async def test_the_items_are_added_copied_and_removed(self, catalog: ProfileCatalog, qtbot: QtBot) -> None:
        dialog = dialog_for(catalog, qtbot, "Startup MVP")
        dialog.items.selectRow(0)

        dialog.duplicate_button.click()
        assert [row.raw() for row in dialog.items.rows] == [dialog.items.rows[0].raw()] * 2
        dialog.add_button.click()
        assert dialog.items.rowCount() == 3
        assert dialog.items.rows[2].quantity.value() == 730
        dialog.items.selectRow(0)
        dialog.remove_button.click()
        dialog.remove_button.click()

        assert dialog.items.rowCount() == len(dialog.items.rows) == 1

    @pytest.mark.parametrize(
        ("name", "concept", "expected"),
        [
            ("", "Virtual machines", "Name: "),
            ("Mine", "Virtual machines", "A profile is already named Mine"),
            ("Typed", "Virtual servers", "'Virtual servers' is not a stored concept"),
        ],
    )
    async def test_an_invalid_profile_keeps_the_form_open(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot, name: str, concept: str, expected: str
    ) -> None:
        dialog = dialog_for(catalog, qtbot)
        dialog.name_edit.setText(name)
        dialog.items.rows[0].label.setText("Servers")
        dialog.items.rows[0].concept.setEditText(concept)

        dialog.accept()

        assert expected in dialog.error_label.text()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert len(await storage.usage_profiles.list()) == 3

    async def test_an_invalid_item_is_named(self, catalog: ProfileCatalog, qtbot: QtBot) -> None:
        dialog = dialog_for(catalog, qtbot)
        dialog.name_edit.setText("Empty label")

        dialog.accept()

        assert dialog.error_label.text().startswith("Item 1, label: The usage label '' is invalid")
        dialog.items.remove_item()
        dialog.accept()
        assert "Add at least one item" in dialog.error_label.text()

    async def test_a_profile_the_storage_refuses_keeps_the_form_open(
        self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot
    ) -> None:
        await storage.usage_profiles.create(UsageProfile(name="Taken meanwhile"))
        dialog = dialog_for(catalog, qtbot)
        dialog.name_edit.setText("Taken meanwhile")
        dialog.items.rows[0].label.setText("Servers")

        dialog.accept()

        qtbot.waitUntil(lambda: dialog.error_label.text().startswith("Not saved:"), timeout=WAIT)
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert all(button.isEnabled() for button in dialog.buttons.buttons())

    async def test_a_value_not_offered_is_kept(self, catalog: ProfileCatalog, storage: Storage, qtbot: QtBot) -> None:
        odd = UsageItem(label="Odd", family="Storage", unit=PriceUnit.GIB, quantity=Decimal("0.5"), os="FreeBSD")
        await storage.usage_profiles.create(UsageProfile(name="Odd one", items=[odd]))
        with qtbot.waitSignal(catalog.changed, timeout=WAIT):
            catalog.reload()
        dialog = dialog_for(catalog, qtbot, "Odd one")

        values: Dict[str, JsonValue] = dialog.items.rows[0].raw()

        assert (values["family"], values["os"], values["quantity"], values["concept"]) == (
            "Storage",
            "FreeBSD",
            "0.5",
            None,
        )
