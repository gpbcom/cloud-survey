from __future__ import annotations

from pytestqt.qtbot import QtBot

from gui.prices.profiles.items.usage_item_row import UsageItemRow
from models.cloud.prices.profiles.usage_item import UsageItem


def test_the_fields_the_row_does_not_edit_are_written_back(qtbot: QtBot) -> None:
    row = UsageItemRow(["Managed document database", "Virtual machines"], [], ["Linux"])
    for widget in row.widgets():
        qtbot.addWidget(widget)
    item = UsageItem.model_validate(
        {
            "label": "Documents",
            "concept": "Managed document database",
            "unit": "hour",
            "quantity": 730,
            "optional": True,
            "usage": {"driver": "instances", "count": 3},
            "fallbacks": [{"label": "Replica set", "concept": "Virtual machines", "unit": "hour", "quantity": 2190}],
        }
    )

    row.load(item.model_dump(mode="json"))
    saved = UsageItem.model_validate(row.raw())

    assert saved.optional
    assert [fallback.label for fallback in saved.fallbacks] == ["Replica set"]
    assert saved.usage == item.usage


def test_a_plain_item_gains_no_field(qtbot: QtBot) -> None:
    row = UsageItemRow(["Virtual machines"], [], ["Linux"])
    for widget in row.widgets():
        qtbot.addWidget(widget)

    row.load(UsageItem(label="VM", unit="hour", quantity=730).model_dump(mode="json"))

    assert set(row.raw()) == {"label", "concept", "family", "unit", "quantity", "minimums", "os", "model", "term"}
