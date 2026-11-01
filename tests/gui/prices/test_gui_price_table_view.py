from __future__ import annotations

from decimal import Decimal
from logging import Logger
from typing import ClassVar, List, Optional, Set

import pytest
from pydantic import BaseModel
from PyQt6.QtCore import QItemSelectionModel
from PyQt6.QtWidgets import QDialog, QMessageBox
from pytestqt.qtbot import QtBot

from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.prices.manager.prices_manager import PricesManager
from gui.prices.rows.price_pager import PricePager
from gui.prices.rows.price_table_view import PriceTableView
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider, PriceOrigin, PriceSourceKind, PriceUnit
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.prices.stored.stored_price import StoredPrice
from models.storage.enums import StorageTable
from storage.storage import Storage

pytestmark = pytest.mark.db

PRICES = StorageTable.SERVICE_PRICES
AWS = CloudProvider.AWS.value


class FakeDialog:
    """A row form accepted at once with fixed values (`result`, set by each test)."""

    result: Optional[CuratedRowValues] = None
    originals: ClassVar[List[CuratedRowValues]] = []

    def __init__(
        self,
        title: str,
        model: type[BaseModel],
        original: CuratedRowValues,
        logger: Optional[Logger] = None,
        hidden: Optional[Set[str]] = None,
        json_fields: Optional[Set[str]] = None,
    ) -> None:
        FakeDialog.originals.append(original)
        self.result_values = FakeDialog.result

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted


def stored(sku: str, region: str = "us-east-1", origin: PriceOrigin = PriceOrigin.CRAWLER) -> StoredPrice:
    return StoredPrice(
        provider=CloudProvider.AWS,
        sku_key=sku,
        service="Amazon EC2",
        region=region,
        unit=PriceUnit.HOUR,
        unit_raw="Hrs",
        price=Decimal("0.1"),
        currency="USD",
        source_url="https://pricing.example/ec2.csv",
        source_kind=PriceSourceKind.API,
        fingerprint="f",
        origin=origin,
        edited=origin is PriceOrigin.USER,
    )


@pytest.fixture
def view(qtbot: QtBot, gui_loop: StorageLoop, monkeypatch: pytest.MonkeyPatch) -> PriceTableView:
    monkeypatch.setattr(PriceTableView, "EDITOR", FakeDialog)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    FakeDialog.result, FakeDialog.originals = None, []
    widget = PriceTableView(Theme(), gui_loop, PRICES, ["region", "model"])
    qtbot.addWidget(widget)
    return widget


def select(view: PriceTableView, row: int) -> None:
    selection = view.view.selectionModel()
    assert selection is not None
    selection.select(
        view.model.index(row, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )


async def test_the_prices_are_read_a_page_at_a_time(
    storage: Storage, view: PriceTableView, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(PricePager, "PAGE_SIZE", 2)
    for sku in "abcde":
        await storage.prices.create(stored(sku))

    view.reload()
    qtbot.waitUntil(lambda: view.model.rowCount() == 2, timeout=10_000)
    assert view.pager.label.text() == "Rows 1\u20132 (more follow)"
    view.pager.next()
    qtbot.waitUntil(lambda: view.pager.label.text() == "Rows 3\u20134 (more follow)", timeout=10_000)
    view.pager.next()
    qtbot.waitUntil(lambda: view.model.rowCount() == 1, timeout=10_000)

    assert view.model.rows[0]["sku_key"] == "e"
    assert not view.pager.next_button.isEnabled()


async def test_a_selection_filters_and_counts_the_prices(storage: Storage, view: PriceTableView, qtbot: QtBot) -> None:
    for sku, region in (("a", "us-east-1"), ("b", "eu-west-1"), ("c", "eu-west-1")):
        await storage.prices.create(stored(sku, region))

    view.set_fixed({"region": ["eu-west-1"]}, {"provider": AWS})

    qtbot.waitUntil(lambda: view.pager.label.text() == "Rows 1\u20132 of 2", timeout=10_000)
    assert {row["sku_key"] for row in view.model.rows} == {"b", "c"}
    assert view.new_button.isEnabled()

    view.clear("Nothing selected.")

    assert view.model.rowCount() == 0
    assert not view.new_button.isEnabled()
    assert view.status_label.text() == "Nothing selected."


async def test_a_late_page_of_a_former_read_is_dropped(view: PriceTableView) -> None:
    view.generation = 5

    view._on_page(4, 0, ([{"sku_key": "old"}], False, None))

    assert view.model.rowCount() == 0


async def test_a_price_changed_by_hand_is_revised_and_the_quotes_cleared(
    storage: Storage, view: PriceTableView, qtbot: QtBot
) -> None:
    await storage.prices.create(stored("a"))
    await storage.usage_profiles.create(UsageProfile(name="web"))
    await storage.price_quotes.create(
        PriceQuote(profile="web", provider=CloudProvider.AWS, region="us-east-1", currency="USD")
    )
    view.reload()
    qtbot.waitUntil(lambda: view.model.rowCount() == 1, timeout=10_000)
    select(view, 0)
    FakeDialog.result = {**view.model.rows[0], "price": "0.08", "edited": True, "origin": PriceOrigin.USER.value}

    with qtbot.waitSignal(view.edited, timeout=10_000) as signal:
        view.edit()

    assert FakeDialog.originals[0]["sku_key"] == "a"
    assert signal.args == ["Price changed: amazon-web-services \u00b7 Amazon EC2 \u00b7 us-east-1 \u00b7 a."]
    qtbot.waitUntil(lambda: view.model.rowCount() == 1 and bool(view.model.rows[0]["edited"]), timeout=10_000)
    history = await storage.prices.history(AWS, "a")
    assert [row.price for row in history] == [Decimal("0.1"), Decimal("0.08")]
    assert history[1].origin is PriceOrigin.USER
    assert await storage.price_quotes.list() == []


async def test_a_new_price_starts_from_the_selection(storage: Storage, view: PriceTableView, qtbot: QtBot) -> None:
    view.set_fixed({"region": ["eu-west-1"]}, {"provider": AWS, "region": "eu-west-1"})
    qtbot.waitUntil(lambda: view.status_label.text() == "No row matches.", timeout=10_000)
    FakeDialog.result = {
        **stored("typed", "eu-west-1").model_dump(mode="json"),
        "origin": PriceOrigin.USER.value,
        "edited": True,
    }

    with qtbot.waitSignal(view.edited, timeout=10_000):
        view.add_row()

    assert FakeDialog.originals[0]["provider"] == AWS
    assert FakeDialog.originals[0]["region"] == "eu-west-1"
    qtbot.waitUntil(lambda: view.model.rowCount() == 1, timeout=10_000)
    (price,) = await storage.prices.list({"provider": [AWS]})
    assert price.sku_key == "typed"
    assert price.edited


@pytest.mark.parametrize(("origin", "kept"), [(PriceOrigin.CRAWLER, 1), (PriceOrigin.USER, 0)])
async def test_a_crawled_price_is_closed_and_a_typed_one_removed(
    storage: Storage, view: PriceTableView, qtbot: QtBot, origin: PriceOrigin, kept: int
) -> None:
    await storage.prices.create(stored("a", origin=origin))
    view.reload()
    qtbot.waitUntil(lambda: view.model.rowCount() == 1, timeout=10_000)
    select(view, 0)

    with qtbot.waitSignal(view.edited, timeout=10_000):
        view.delete()

    qtbot.waitUntil(lambda: view.model.rowCount() == 0, timeout=10_000)
    assert await storage.prices.list({"provider": [AWS]}) == []
    assert len(await storage.prices.history(AWS, "a")) == kept


async def test_the_manager_lists_every_price_table(storage: Storage, gui_loop: StorageLoop, qtbot: QtBot) -> None:
    await storage.prices.create(stored("a"))
    await storage.usage_profiles.create(UsageProfile(name="web"))
    manager = PricesManager(Theme(), gui_loop)
    qtbot.addWidget(manager)

    manager.open_on(StorageTable.USAGE_PROFILES)

    assert manager.tabs.currentWidget() is manager.views[StorageTable.USAGE_PROFILES]
    assert manager.tabs.count() == 5
    qtbot.waitUntil(lambda: manager.views[PRICES].model.rowCount() == 1, timeout=10_000)
    qtbot.waitUntil(lambda: manager.views[StorageTable.USAGE_PROFILES].model.rowCount() == 1, timeout=10_000)
    assert manager.views[StorageTable.PRICE_QUOTES].model.rowCount() == 0
    manager.views[PRICES].edited.emit("Price changed.")
    assert manager.status_label.text() == "Price changed."
