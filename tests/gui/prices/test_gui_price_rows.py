from __future__ import annotations

from typing import List

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont
from pytestqt.qtbot import QtBot

from gui.catalogues.rows.curated_row_model import CuratedRowValues
from gui.catalogues.rows.row_editor_dialog import RowEditorDialog
from gui.prices.filters.price_filter_bar import PriceFilterBar
from gui.prices.rows.price_layouts import PriceLayouts
from gui.prices.rows.price_pager import PricePager
from gui.prices.rows.price_row_model import PriceRowModel
from gui.theme import Theme
from models.cloud.enums import PriceOrigin, PriceUnit
from models.cloud.prices.stored.stored_free_tier import StoredFreeTier
from models.cloud.prices.stored.stored_price import StoredPrice
from models.storage.enums import StorageTable

PRICES = StorageTable.SERVICE_PRICES

PRICE: CuratedRowValues = {
    "id": 7,
    "provider": "amazon-web-services",
    "sku_key": "ABC.hour",
    "service": "Amazon EC2",
    "region": "us-east-1",
    "unit": "hour",
    "unit_raw": "Hrs",
    "price": "0.104000000000",
    "currency": "USD",
    "model": "on-demand",
    "term": "none",
    "tier_start": "0",
    "tier_end": None,
    "source_url": "https://pricing.example/ec2.csv",
    "source_kind": "api",
    "fingerprint": "abc",
    "origin": "crawler",
    "edited": False,
    "valid_from": "2026-10-01T08:30:00Z",
    "valid_to": None,
    "attributes": {"tenancy": "Shared"},
}


class TestPriceLayouts:
    @pytest.mark.parametrize(
        ("field", "row", "text"),
        [
            ("price", PRICE, "0.104"),
            ("price", {**PRICE, "price": "0E-12"}, "0"),
            ("price", {**PRICE, "price": "100.000"}, "100"),
            ("price", {**PRICE, "price": None}, ""),
            ("tier", PRICE, ""),
            ("tier", {**PRICE, "tier_start": "10.0", "tier_end": None}, "10\u2013\u221e"),
            ("tier", {**PRICE, "tier_start": "0", "tier_end": "750"}, "0\u2013750"),
            ("valid_from", PRICE, "2026-10-01 08:30"),
            ("items", {"items": [{}, {}]}, "2 items"),
            ("region", PRICE, "us-east-1"),
        ],
    )
    def test_cells_are_written_for_reading(self, field: str, row: CuratedRowValues, text: str) -> None:
        assert PriceLayouts().cell(row, field) == text

    def test_a_row_is_named_by_its_key(self) -> None:
        assert (
            PriceLayouts().describe(PRICES, PRICE)
            == "amazon-web-services \u00b7 Amazon EC2 \u00b7 us-east-1 \u00b7 ABC.hour"
        )

    def test_a_new_row_starts_from_the_table_then_the_selection(self) -> None:
        values = PriceLayouts().template(PRICES, {"provider": "amazon-web-services", "product_id": 3})

        assert values["provider"] == "amazon-web-services"
        assert values["product_id"] == 3
        assert values["source_kind"] == "user"

    @pytest.mark.parametrize(
        ("table", "row", "crawled", "current"),
        [
            (PRICES, PRICE, True, True),
            (PRICES, {**PRICE, "origin": "user"}, False, True),
            (PRICES, {**PRICE, "valid_to": "2026-10-02T00:00:00Z"}, True, False),
            (StorageTable.USAGE_PROFILES, {"name": "web"}, False, True),
        ],
    )
    def test_crawled_and_current_rows_are_told(
        self, table: StorageTable, row: CuratedRowValues, crawled: bool, current: bool
    ) -> None:
        layouts = PriceLayouts()

        assert layouts.is_crawled(table, row) is crawled
        assert layouts.is_current(table, row) is current

    def test_every_table_has_its_layout(self) -> None:
        for table in PriceLayouts.TABLES:
            for mapping in (
                PriceLayouts.TITLES,
                PriceLayouts.MODELS,
                PriceLayouts.COLUMNS,
                PriceLayouts.KEYS,
                PriceLayouts.HIDDEN,
                PriceLayouts.JSON_FIELDS,
                PriceLayouts.FILTERS,
                PriceLayouts.TEMPLATES,
            ):
                assert table in mapping


class TestPriceRowModel:
    def test_edited_rows_are_bold_and_former_rows_muted(self, qtbot: QtBot) -> None:
        theme = Theme()
        model = PriceRowModel(theme, PRICES)
        model.set_rows([PRICE, {**PRICE, "edited": True}, {**PRICE, "valid_to": "2026-10-02T00:00:00Z"}])

        price_column = [field for _, field in PriceLayouts.COLUMNS[PRICES]].index("price")

        assert model.rowCount() == 3
        assert model.data(model.index(0, price_column)) == "0.104"
        assert model.data(model.index(0, 0), Qt.ItemDataRole.FontRole) is None
        font = model.data(model.index(1, 0), Qt.ItemDataRole.FontRole)
        assert isinstance(font, QFont)
        assert font.bold()
        muted = model.data(model.index(2, 0), Qt.ItemDataRole.ForegroundRole)
        assert isinstance(muted, QColor)
        assert muted.name() == theme.TEXT_MUTED
        assert "Amazon EC2" in str(model.data(model.index(0, 0), Qt.ItemDataRole.ToolTipRole))
        assert model.headerData(price_column, Qt.Orientation.Horizontal) == "Price"
        assert model.row(5) is None


class TestPricePager:
    def test_the_pages_move_forward_and_back(self, qtbot: QtBot) -> None:
        pager = PricePager()
        qtbot.addWidget(pager)
        moves: List[int] = []
        pager.moved.connect(moves.append)

        pager.show_page(0, 200, True, 450)
        pager.next()
        pager.show_page(200, 200, True, None)
        pager.previous()
        pager.show_page(400, 50, False, None)
        pager.next()

        assert moves == [200, 0]
        assert pager.label.text() == "Rows 401\u2013450"
        assert not pager.next_button.isEnabled()
        assert pager.previous_button.isEnabled()

    def test_a_counted_first_page_tells_the_total(self, qtbot: QtBot) -> None:
        pager = PricePager()
        qtbot.addWidget(pager)

        pager.show_page(0, 200, True, 12345)

        assert pager.label.text() == "Rows 1\u2013200 of 12,345"
        assert not pager.previous_button.isEnabled()


class TestPriceFilterBar:
    def test_listed_and_typed_filters_are_read(self, qtbot: QtBot) -> None:
        bar = PriceFilterBar(["provider", "region", "model"], history=True)
        qtbot.addWidget(bar)
        bar.set_choices("region", ["eu-west-1", "us-east-1"])

        with qtbot.waitSignal(bar.changed):
            bar.boxes["provider"].setCurrentIndex(bar.boxes["provider"].findData("microsoft-azure"))
        with qtbot.waitSignal(bar.changed, timeout=2000):
            bar.boxes["region"].setEditText("eu-west-1")

        assert bar.filters() == {"provider": ["microsoft-azure"], "region": ["eu-west-1"]}
        assert bar.current()
        assert bar.history_box is not None
        bar.history_box.setChecked(True)
        assert not bar.current()

        bar.reset()

        assert bar.filters() == {}


class TestPriceRowForm:
    def test_hidden_and_json_fields_follow_the_table(self, qtbot: QtBot) -> None:
        dialog = RowEditorDialog(
            "Edit", StoredPrice, PRICE, hidden=PriceLayouts.HIDDEN[PRICES], json_fields=PriceLayouts.JSON_FIELDS[PRICES]
        )
        qtbot.addWidget(dialog)
        dialog.lines["price"].setText("0.09")
        dialog.texts["attributes"].setPlainText('{"tenancy": "Dedicated"}')

        dialog.accept()

        assert "fingerprint" not in dialog.lines
        assert "id" not in dialog.lines
        assert dialog.result_values is not None
        assert dialog.result_values["price"] == "0.09"
        assert dialog.result_values["attributes"] == {"tenancy": "Dedicated"}
        assert dialog.result_values["edited"] is True
        assert dialog.result_values["origin"] == PriceOrigin.USER.value
        assert dialog.result_values["fingerprint"] == "abc"

    def test_an_optional_enumeration_offers_an_empty_choice(self, qtbot: QtBot) -> None:
        row: CuratedRowValues = {
            "provider": "amazon-web-services",
            "free_key": "lambda",
            "service": "AWS Lambda",
            "kind": "always-free",
            "unit": None,
            "source_url": "https://aws.example/free",
            "source_kind": "page",
            "region_scope": "global",
            "fingerprint": "f",
        }
        dialog = RowEditorDialog("New", StoredFreeTier, row, hidden=PriceLayouts.HIDDEN[StorageTable.FREE_TIERS])
        qtbot.addWidget(dialog)

        box = dialog.choices["unit"]
        assert box.itemData(0) is None
        assert box.currentData() is None
        box.setCurrentIndex(box.findData(PriceUnit.REQUEST.value))
        dialog.accept()

        assert dialog.result_values is not None
        assert dialog.result_values["unit"] == PriceUnit.REQUEST.value

    def test_a_model_without_origin_is_not_marked(self, qtbot: QtBot) -> None:
        source: CuratedRowValues = {
            "provider": "amazon-web-services",
            "source_key": "AmazonEC2",
            "rows": 3,
            "status": "fetched",
        }
        dialog = RowEditorDialog("Edit", PriceLayouts.MODELS[StorageTable.PRICE_SOURCES], source, hidden=set())
        qtbot.addWidget(dialog)

        dialog.accept()

        assert dialog.result_values is not None
        assert "edited" not in dialog.result_values
        assert "origin" not in dialog.result_values

    def test_a_new_price_form_starts_from_the_model_defaults(self, qtbot: QtBot) -> None:
        layouts = PriceLayouts()
        template = layouts.template(PRICES, {"provider": "amazon-web-services", "product_id": 3})
        dialog = RowEditorDialog(
            "New", StoredPrice, template, hidden=layouts.HIDDEN[PRICES], json_fields=layouts.JSON_FIELDS[PRICES]
        )
        qtbot.addWidget(dialog)
        dialog.lines["sku_key"].setText("typed.hour")
        dialog.lines["service"].setText("Amazon EC2")
        dialog.lines["source_url"].setText("https://aws.example/pricing")
        dialog.lines["price"].setText("0.5")

        dialog.accept()

        assert dialog.lines["unit_factor"].text() == "1"
        assert dialog.result_values is not None
        assert dialog.result_values["product_id"] == 3
        assert dialog.result_values["model"] == "on-demand"
        assert dialog.result_values["origin"] == PriceOrigin.USER.value
