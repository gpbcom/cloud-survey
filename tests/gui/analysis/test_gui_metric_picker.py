from __future__ import annotations

from typing import Optional

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialogButtonBox
from pytestqt.qtbot import QtBot

from analytics.drivers.catalog.driver_help_loader import DriverHelpLoader
from analytics.drivers.catalog.metric_catalog_loader import MetricCatalogLoader
from gui.analysis.drivers.controls.driver_controls import DriverControls
from gui.analysis.drivers.notes.criterion_tooltip import CriterionTooltip
from gui.analysis.drivers.pickers.metric_picker_dialog import MetricPickerDialog
from gui.theme import Theme
from models.drivers.enums import DriverRole, MetricFamily, MetricSource, ProviderMetric
from models.drivers.help.driver_help import DriverHelp
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.metrics.metric_coverage import MetricCoverage


@pytest.fixture(scope="module")
def catalog() -> MetricCatalog:
    return MetricCatalogLoader().load()


@pytest.fixture(scope="module")
def help_() -> DriverHelp:
    return DriverHelpLoader().load()


def dialog(
    qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp, role: DriverRole, limit: Optional[int] = None
) -> MetricPickerDialog:
    tooltips = CriterionTooltip(Theme(), catalog, help_)
    tooltips.set_coverage(
        [
            MetricCoverage(
                metric=ProviderMetric.COMPANY_EBITDA,
                providers=18,
                first="1982Q2",
                last="2026Q3",
                observations=384,
                sources=[MetricSource.TRENDS],
            )
        ]
    )
    built = MetricPickerDialog(Theme(), catalog, tooltips, role, [], limit, DriverControls.DEFAULT_CRITERIA)
    qtbot.addWidget(built)
    return built


class TestMetricPickerDialog:
    def test_a_family_box_picks_and_clears_its_whole_family(
        self, qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp
    ) -> None:
        picker = dialog(qtbot, catalog, help_, DriverRole.TARGET)
        family = next(
            picker.tree.topLevelItem(index)
            for index in range(picker.tree.topLevelItemCount())
            if picker.tree.topLevelItem(index).text(0).startswith("Company profit")  # type: ignore[union-attr]
        )
        assert family is not None
        members = {definition.metric for definition in catalog.of_family(MetricFamily.PROFITABILITY)}

        family.setCheckState(0, Qt.CheckState.Checked)
        assert set(picker.picks()) == members
        assert picker.counter.text() == f"{len(members)} picked"
        assert picker.chips.layout().count() == len(members)  # type: ignore[union-attr]

        family.setCheckState(0, Qt.CheckState.Unchecked)
        assert picker.picks() == []
        assert not picker.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()  # type: ignore[union-attr]
        assert "Pick at least one target" in picker.message.text()

    def test_the_search_shows_the_matching_metrics_only(
        self, qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp
    ) -> None:
        picker = dialog(qtbot, catalog, help_, DriverRole.CRITERION)

        picker.search.setText("ebitda")

        shown = [metric for metric, item in picker.tree.items.items() if not item.isHidden()]
        assert ProviderMetric.COMPANY_EBITDA in shown
        assert ProviderMetric.COMPANY_NET_DEBT_TO_EBITDA in shown
        assert ProviderMetric.REGIONS not in shown
        picker.search.setText("no such metric anywhere")
        assert picker.message.text() == "No metric matches the search."
        picker.search.clear()
        picker.with_data.setChecked(True)
        assert [metric for metric, item in picker.tree.items.items() if not item.isHidden()] == [
            ProviderMetric.COMPANY_EBITDA
        ]

    def test_picks_past_the_limit_are_refused_with_a_message(
        self, qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp
    ) -> None:
        picker = dialog(qtbot, catalog, help_, DriverRole.CRITERION, DriverControls.MAX_CRITERIA)
        metrics = [definition.metric for definition in catalog.definitions]

        for metric in metrics[: DriverControls.MAX_CRITERIA + 1]:
            picker.tree.items[metric].setCheckState(0, Qt.CheckState.Checked)

        assert len(picker.picks()) == DriverControls.MAX_CRITERIA
        assert metrics[DriverControls.MAX_CRITERIA] not in picker.picks(), "the newest pick is refused"
        assert f"At most {DriverControls.MAX_CRITERIA} can be picked" in picker.message.text()
        assert picker.counter.text() == f"{DriverControls.MAX_CRITERIA} of {DriverControls.MAX_CRITERIA} picked"

    def test_the_card_defines_the_metric_focused_and_how_to_read_it(
        self, qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp
    ) -> None:
        picker = dialog(qtbot, catalog, help_, DriverRole.CRITERION)
        definition = catalog.get(ProviderMetric.COMPANY_EBITDA)
        assert definition is not None
        assert "Hover or select a metric" in picker.card.toPlainText()

        picker.tree.setCurrentItem(picker.tree.items[ProviderMetric.COMPANY_EBITDA])

        text = picker.card.toPlainText()
        assert definition.label in text
        assert "How to read it" in text
        assert definition.reading[:60] in text
        assert definition.formula in text
        assert "Company figure per quarter" in text, "the period rule of a company metric"
        assert "18 providers, 1982Q2 to 2026Q3, 384 measures" in text
        assert "COMPANY PROFIT · CAN BE A TARGET" in text

    def test_a_chip_removes_its_pick_and_ok_returns_the_picks_in_menu_order(
        self, qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp
    ) -> None:
        picker = dialog(qtbot, catalog, help_, DriverRole.CRITERION)
        picker.tree.set_picked([ProviderMetric.REGIONS, ProviderMetric.PRODUCTS, ProviderMetric.CAPEX])

        picker._on_chip(ProviderMetric.REGIONS)

        assert picker.picks() == [ProviderMetric.PRODUCTS, ProviderMetric.CAPEX]
        picker._on_defaults()
        assert picker.picks() == [
            metric
            for metric in (definition.metric for definition in catalog.definitions)
            if metric in DriverControls.DEFAULT_CRITERIA
        ]
        picker._on_clear()
        assert picker.picks() == []

    def test_the_controls_take_the_dialog_picks(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)
        picker = controls.picker(DriverRole.TARGET)
        qtbot.addWidget(picker)
        assert picker.picks() == controls.targets, "the dialog opens on the current picks"

        picker.tree.set_picked([ProviderMetric.REVENUE, ProviderMetric.COMPANY_EBITDA])
        controls.apply(DriverRole.TARGET, picker.picks())

        assert [query.target for query in controls.queries()] == [ProviderMetric.REVENUE, ProviderMetric.COMPANY_EBITDA]

    def test_a_target_too_few_providers_measure_is_flagged(
        self, qtbot: QtBot, catalog: MetricCatalog, help_: DriverHelp
    ) -> None:
        tooltips = CriterionTooltip(Theme(), catalog, help_)
        tooltips.set_coverage(
            [
                MetricCoverage(
                    metric=ProviderMetric.DELETIONS,
                    providers=3,
                    first="2026Q4",
                    last="2026Q4",
                    observations=3,
                    sources=[MetricSource.TRENDS],
                ),
                MetricCoverage(
                    metric=ProviderMetric.MARKET_SHARE,
                    providers=4,
                    first="2014Q3",
                    last="2026Q2",
                    observations=67,
                    sources=[MetricSource.TRENDS],
                ),
            ]
        )
        picker = MetricPickerDialog(Theme(), catalog, tooltips, DriverRole.TARGET, [])
        qtbot.addWidget(picker)

        assert picker.tree.items[ProviderMetric.DELETIONS].text(1).startswith("⚠ 3 prov.")
        assert "needs 4" in picker.tree.items[ProviderMetric.DELETIONS].toolTip(1)
        assert picker.tree.items[ProviderMetric.MARKET_SHARE].text(1).startswith("4 prov.")
        picker.tree.setCurrentItem(picker.tree.items[ProviderMetric.MARKET_SHARE])
        assert "fit at most 1 criteria" in picker.card.toPlainText()
        picker.tree.setCurrentItem(picker.tree.items[ProviderMetric.DELETIONS])
        assert "no regression on the latest quarter" in picker.card.toPlainText()
