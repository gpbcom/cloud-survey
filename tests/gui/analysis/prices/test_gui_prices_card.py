from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget
from pytestqt.qtbot import QtBot

from gui.analysis.prices.prices_card import PricesCard
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.theme import Theme
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.enums import PriceIndicator, PricingCard, PricingColumn


@pytest.fixture
def card(qtbot: QtBot) -> PricesCard:
    built = PricesCard("analysis/pricing", ChartStateStore(), Theme(), MagicMock())
    qtbot.addWidget(built)
    built.resize(1200, 800)
    built.show()
    return built


class TestPricesCard:
    def test_the_three_modes_are_one_card(self, card: PricesCard) -> None:
        assert card.view_keys() == ["compare", "evolution", "indicators"]
        assert card.titles() == ["Compare", "Evolution", "Indicators"]

    def test_the_glossary_floats_over_the_card(self, card: PricesCard) -> None:
        card.glossary_button.setChecked(True)

        assert card.glossary.isVisible()
        assert card.glossary.geometry().right() <= card.width()
        card.glossary_button.setChecked(False)
        assert card.glossary.isHidden()

    def test_an_info_of_the_comparison_opens_the_glossary(self, card: PricesCard) -> None:
        card.compare.glossary_requested.emit(PriceIndicator.REFERENCE_INDEX.value)

        assert card.glossary.isVisible()
        assert card.glossary_button.isChecked()
        current = card.glossary.entries.currentItem()
        assert current is not None
        assert current.text() == "Reference index"

    def test_a_table_header_opens_its_indicator(self, card: PricesCard) -> None:
        table = card.pricing.tables[PricingCard.BACKTEST]
        title = card.help.title("columns", PricingColumn.RATIO.value)
        table.fill([title], [""], [])

        card._on_header(table, 0)

        current = card.glossary.entries.currentItem()
        assert current is not None
        assert current.text() == "Forecast ratio"

    def test_the_profiles_reach_every_mode(self, card: PricesCard) -> None:
        card.set_profiles([UsageProfile(name="Web")])

        assert card.compare.controls.profile_box.findData("Web") >= 0
        assert card.pricing.profile_box.findData("Web") >= 0

    def test_the_hint_and_the_glossary_button_share_the_mode_row(self, card: PricesCard) -> None:
        row = card.views.tabs.parentWidget()

        assert row is not None
        assert card.glossary_button.parentWidget() is row
        assert card.controls.isHidden()
        assert any(label.text() == PricesCard.HINT for label in row.findChildren(QLabel))

    def test_the_chart_is_not_fitted_outside_a_scrolled_column(self, card: PricesCard) -> None:
        card._fit()

        assert card.viewport is None
        assert card.compare.charts.minimumHeight() == PricesCard.CHART_HEIGHT

    def test_focus_shows_the_chart_alone_until_brought_back(self, card: PricesCard, qtbot: QtBot) -> None:
        card.glossary_button.setChecked(True)

        card.focus_button.setChecked(True)

        for row in (card.mode_row, card.compare.bar, card.evolution_bar, card.indicators.controls):
            assert row.isHidden()
        assert card.compare.drawer.toggle.isHidden()
        assert all(drawer.toggle.isHidden() for drawer in card.pricing.views.values())
        assert not card.glossary_button.isChecked()
        assert card.exit_button.isVisible()
        assert card.exit_button.geometry().right() <= card.width()
        assert card.escape.isEnabled()
        card.exit_button.click()
        assert not card.focus_button.isChecked()
        assert not card.mode_row.isHidden()
        assert not card.compare.bar.isHidden()
        assert not card.compare.drawer.toggle.isHidden()
        assert card.exit_button.isHidden()
        assert not card.escape.isEnabled()

    def test_escape_brings_the_rows_back(self, card: PricesCard) -> None:
        card.focus_button.setChecked(True)

        card.escape.activated.emit()

        assert not card.focus_button.isChecked()
        assert not card.mode_row.isHidden()

    def test_the_focus_button_sits_on_the_mode_row(self, card: PricesCard) -> None:
        assert card.focus_button.parentWidget() is card.mode_row
        assert card.focus_button.text().endswith(card.help.title("controls", "focus"))


def test_the_chart_fills_the_visible_height_of_the_column(qtbot: QtBot) -> None:
    built = PricesCard("analysis/pricing", ChartStateStore(), Theme(), MagicMock())
    section = QWidget()
    layout = QVBoxLayout(section)
    layout.addWidget(QLabel("Prices"))
    layout.addWidget(built)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(section)
    qtbot.addWidget(area)
    area.resize(1200, 1000)
    area.show()
    viewport = area.viewport()
    assert viewport is not None

    qtbot.waitUntil(lambda: abs(section.height() - viewport.height()) <= 1, timeout=3000)

    assert built.viewport is viewport
    assert built.compare.charts.height() > PricesCard.CHART_HEIGHT
    area.resize(1200, 500)
    qtbot.waitUntil(lambda: built.compare.charts.minimumHeight() == PricesCard.CHART_HEIGHT, timeout=3000)
