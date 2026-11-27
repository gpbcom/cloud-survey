from __future__ import annotations

import pytest
from pytestqt.qtbot import QtBot

from analytics.pricing.help_loader import PricingHelpLoader
from gui.analysis.prices.glossary.definition_html import DefinitionHtml
from gui.analysis.prices.glossary.glossary_pane import GlossaryPane
from gui.analysis.prices.glossary.info_button import InfoButton
from gui.theme import Theme
from models.pricing.enums import IndicatorTone, PriceIndicator
from models.pricing.help.pricing_help import PricingHelp


@pytest.fixture(scope="module")
def help_texts() -> PricingHelp:
    return PricingHelpLoader().load()


@pytest.fixture
def writer() -> DefinitionHtml:
    return DefinitionHtml(Theme())


class TestDefinitions:
    def test_every_indicator_is_defined_and_its_terms_are_in_its_formula(self, help_texts: PricingHelp) -> None:
        for indicator in PriceIndicator:
            definition = help_texts.indicator(indicator.value)
            assert definition is not None, f"{indicator.value} has no definition"
            assert all(term.symbol in definition.formula for term in definition.terms), indicator.value
            assert definition.reading
            assert definition.meaning

    def test_each_term_takes_the_same_colour_in_the_formula_and_the_list(
        self, help_texts: PricingHelp, writer: DefinitionHtml
    ) -> None:
        definition = help_texts.indicator(PriceIndicator.REFERENCE_INDEX.value)
        assert definition is not None

        formula, terms = writer.formula(definition), writer.terms(definition)

        for index in range(len(definition.terms)):
            color = Theme.TERM_COLORS[index % len(Theme.TERM_COLORS)]
            assert f"color:{color}" in formula
            assert f"color:{color}" in terms

    def test_a_short_symbol_is_not_coloured_inside_a_word(
        self, help_texts: PricingHelp, writer: DefinitionHtml
    ) -> None:
        definition = help_texts.indicator(PriceIndicator.LEADS.value)
        assert definition is not None

        assert "F-test" in writer.formula(definition), "the p of the terms does not split F-test"

    def test_the_popover_marks_the_band_of_a_value(self, help_texts: PricingHelp, writer: DefinitionHtml) -> None:
        definition = help_texts.indicator(PriceIndicator.RATIO.value)
        assert definition is not None

        popover = writer.tooltip(definition, 0.5)

        assert "◀ this value" in popover
        assert Theme.TONE_COLORS[IndicatorTone.GOOD] in popover
        assert "How to read it" in popover

    def test_the_page_adds_the_example_and_the_pitfalls(self, help_texts: PricingHelp, writer: DefinitionHtml) -> None:
        definition = help_texts.indicator(PriceIndicator.INDEX.value)
        assert definition is not None

        page = writer.page(definition)

        assert "Example" in page
        assert "Pitfalls" in page


class TestGlossaryPane:
    def test_the_pane_opens_on_an_indicator(self, qtbot: QtBot, help_texts: PricingHelp) -> None:
        pane = GlossaryPane(Theme(), help_texts)
        qtbot.addWidget(pane)

        assert pane.isHidden()
        assert pane.show_indicator(PriceIndicator.RHO.value)
        assert pane.isVisible()
        current = pane.entries.currentItem()
        assert current is not None
        assert current.text().startswith("Correlation")
        assert "Spearman" in pane.page.toPlainText()

    def test_an_unknown_indicator_opens_nothing(self, qtbot: QtBot, help_texts: PricingHelp) -> None:
        pane = GlossaryPane(Theme(), help_texts)
        qtbot.addWidget(pane)

        assert not pane.show_indicator("unknown")
        assert pane.isHidden()

    def test_the_search_filters_the_indicators(self, qtbot: QtBot, help_texts: PricingHelp) -> None:
        pane = GlossaryPane(Theme(), help_texts)
        qtbot.addWidget(pane)

        pane.search.setText("egress")

        shown = [pane.entries.item(row) for row in range(pane.entries.count())]
        titles = [item.text() for item in shown if item is not None and not item.isHidden()]
        assert "Egress per GiB" in titles
        assert "Forecast ratio" not in titles

    def test_closing_the_pane_says_so(self, qtbot: QtBot, help_texts: PricingHelp) -> None:
        pane = GlossaryPane(Theme(), help_texts)
        qtbot.addWidget(pane)
        pane.show_indicator(PriceIndicator.INDEX.value)

        with qtbot.waitSignal(pane.closed, timeout=1000):
            pane._close()
        assert pane.isHidden()

    def test_an_empty_help_says_it_has_no_definition(self, qtbot: QtBot) -> None:
        pane = GlossaryPane(Theme(), PricingHelp())
        qtbot.addWidget(pane)

        assert "No definition" in pane.page.toPlainText()


class TestInfoButton:
    def test_the_button_explains_then_asks_for_the_glossary(
        self, qtbot: QtBot, help_texts: PricingHelp, writer: DefinitionHtml
    ) -> None:
        button = InfoButton(PriceIndicator.WORKLOAD_COST.value, help_texts, writer)
        qtbot.addWidget(button)

        assert "Workload cost" in button.toolTip()
        with qtbot.waitSignal(button.requested, timeout=1000) as caught:
            button.click()
        assert caught.args == [PriceIndicator.WORKLOAD_COST.value]

    def test_an_undefined_indicator_says_so(self, qtbot: QtBot, writer: DefinitionHtml) -> None:
        button = InfoButton("nothing", PricingHelp(), writer)
        qtbot.addWidget(button)

        assert "No definition" in button.toolTip()
