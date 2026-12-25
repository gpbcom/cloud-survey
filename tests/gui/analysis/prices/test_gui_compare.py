from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QComboBox, QTextBrowser
from pytestqt.qtbot import QtBot

from analytics.pricing.file_loader import PricingFileLoader
from analytics.pricing.help_loader import PricingHelpLoader
from conf import PRICE_REGIONS_PATH
from gui.analysis.prices.compare.controls import CompareControls
from gui.analysis.prices.compare.panel import ComparePanel
from gui.theme import Theme
from models.cloud.enums import CloudProvider, CompanySegment
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.compare.line import CompareLine
from models.pricing.compare.region_choice import RegionChoice
from models.pricing.compare.result import CompareResult
from models.pricing.enums import (
    CompareMode,
    ConfigurationKind,
    CostPeriod,
    FinOpsLever,
    GrowthGap,
    OptimisationMethod,
    PriceValueMode,
    ResidencyRule,
)
from models.pricing.finops.lever_coverage import LeverCoverage
from models.pricing.growth.line import GrowthLine
from models.pricing.help.pricing_help import PricingHelp
from models.pricing.location.region_catalog import RegionCatalog
from models.pricing.optimise.configuration import Configuration
from models.pricing.optimise.configuration_item import ConfigurationItem

JAN, FEB = date(2025, 1, 31), date(2025, 2, 28)


@pytest.fixture(scope="module")
def help_texts() -> PricingHelp:
    return PricingHelpLoader().load()


@pytest.fixture
def controls(qtbot: QtBot, help_texts: PricingHelp) -> CompareControls:
    built = CompareControls(Theme(), help_texts)
    qtbot.addWidget(built)
    built.set_profiles([UsageProfile(name="Web", segment=CompanySegment.STARTUP)])
    built.set_countries(PricingFileLoader().load(RegionCatalog, PRICE_REGIONS_PATH).countries)
    return built


@pytest.fixture
def panel(qtbot: QtBot, help_texts: PricingHelp) -> ComparePanel:
    built = ComparePanel(Theme(), MagicMock(), help_texts)
    qtbot.addWidget(built)
    return built


def pick(box: QComboBox, value: str) -> None:
    index = box.findData(value)
    assert index >= 0, value
    box.setCurrentIndex(index)


class TestCompareControls:
    def test_the_query_follows_the_pickers(self, controls: CompareControls) -> None:
        pick(controls.country_box, "fr")
        pick(controls.residency_box, ResidencyRule.JURISDICTION.value)
        pick(controls.value_box, PriceValueMode.REFERENCE_INDEX.value)
        pick(controls.reference_box, CloudProvider.SCALEWAY.value)
        pick(controls.period_box, CostPeriod.YEAR.value)

        query = controls.query()

        assert query.mode is CompareMode.PROFILE
        assert query.profile == "Web"
        assert (query.country, query.residency) == ("fr", ResidencyRule.JURISDICTION)
        assert query.value_mode is PriceValueMode.REFERENCE_INDEX
        assert query.reference is CloudProvider.SCALEWAY
        assert query.period is CostPeriod.YEAR
        assert "France" in controls.summary()
        assert "index" in controls.summary()

    def test_the_pickers_shown_follow_the_comparison(self, controls: CompareControls) -> None:
        controls.show()

        pick(controls.mode_box, CompareMode.GROWTH.value)

        assert controls.scenario_box.isVisible()
        assert controls.founded.isVisible()
        assert not controls.profile_box.isVisible()
        pick(controls.mode_box, CompareMode.CATEGORY.value)
        assert controls.category_box.isVisible()
        assert not controls.period_box.isVisible(), "a category median is per unit, not per period"

    def test_the_reference_is_offered_only_for_the_index(self, controls: CompareControls) -> None:
        assert not controls.reference_box.isEnabled()

        pick(controls.value_box, PriceValueMode.REFERENCE_INDEX.value)

        assert controls.reference_box.isEnabled()

    def test_the_regions_picked_replace_the_location(self, controls: CompareControls) -> None:
        controls.set_regions({CloudProvider.SCALEWAY: ["fr-par-1", "nl-ams-1"]})

        controls._override(CloudProvider.SCALEWAY, "nl-ams-1", True)

        assert controls.query().overrides == {CloudProvider.SCALEWAY: ["nl-ams-1"]}
        assert controls.regions_button.text() == "Regions… (1)"
        controls._override(CloudProvider.SCALEWAY, "nl-ams-1", False)
        assert controls.query().overrides == {}

    def test_an_info_asks_for_the_glossary(self, qtbot: QtBot, controls: CompareControls) -> None:
        with qtbot.waitSignal(controls.glossary_requested, timeout=1000) as caught:
            controls.infos[0].click()

        assert caught.args == [controls.infos[0].key]


class TestComparePanel:
    def test_the_shipped_scenarios_and_countries_are_offered(self, panel: ComparePanel) -> None:
        assert panel.controls.scenario_box.count() == len(panel.growth.scenarios) > 0
        assert panel.controls.country_box.count() == len(panel.catalog.countries) + 1

    def test_compare_submits_a_read(self, panel: ComparePanel) -> None:
        panel.draw()

        assert panel.generation == 1
        assert not panel.controls.draw_button.isEnabled()
        panel.loop.submit.assert_called_once()  # type: ignore[attr-defined]

    def test_a_comparison_is_drawn_with_its_table(self, panel: ComparePanel) -> None:
        panel.generation = 1
        query = panel.controls.query()
        result = CompareResult(
            lines=[
                CompareLine(
                    key="aws",
                    label="amazon-web-services",
                    provider=CloudProvider.AWS,
                    points=[(JAN, 100.0), (FEB, 100.0)],
                ),
                CompareLine(
                    key="scw", label="scaleway", provider=CloudProvider.SCALEWAY, points=[(JAN, 80.0), (FEB, 62.0)]
                ),
            ],
            choices=[
                RegionChoice(
                    provider=CloudProvider.SCALEWAY, regions=["fr-par-1"], label="fr-par (Paris, 0 km)", distance_km=0
                )
            ],
            unit="index, amazon-web-services = 100",
            value_mode=PriceValueMode.REFERENCE_INDEX,
            reference=CloudProvider.AWS,
            notes=["ovh-cloud: No region allowed."],
        )

        panel._on_outcome(1, query, ({CloudProvider.SCALEWAY: ["fr-par-1"]}, result))

        assert [line.key for line in panel.chart.lines] == ["aws", "scw"]
        assert panel.table.rowCount() == 2
        assert panel.table.cells()[1][6] == "62.0"
        titles = [panel.details.tabText(index) for index in range(panel.details.count())]
        assert titles[0] == "Ranking"
        assert titles[1] == "Scaleway · 62", "the cheapest provider first"
        assert titles[-1] == "Not compared (1)", "OVHcloud, named in a note"
        page = panel.details.widget(1)
        assert isinstance(page, QTextBrowser)
        assert "fr-par (Paris, 0 km)" in page.toPlainText()
        left = panel.details.widget(panel.details.count() - 1)
        assert isinstance(left, QTextBrowser)
        assert "OVHcloud: No region allowed." in left.toPlainText(), "named for people, not as a key"
        assert panel.controls.regions == {CloudProvider.SCALEWAY: ["fr-par-1"]}
        good = Theme.TONE_COLORS[next(iter(Theme.TONE_COLORS))]
        item = panel.table.item(1, 6)
        assert item is not None
        assert item.foreground().color().name() == good

    def test_a_late_comparison_is_dropped(self, panel: ComparePanel) -> None:
        panel.generation = 2

        panel._on_outcome(1, panel.controls.query(), ({}, CompareResult(notes=["late"])))

        assert panel.table.rowCount() == 0


class TestProviderNotes:
    def test_a_growth_tab_groups_the_months_without_cost(self, panel: ComparePanel) -> None:
        growth = GrowthLine(
            provider=CloudProvider.AWS,
            monthly=[(FEB, 10.0)],
            cumulative=[(FEB, 10.0)],
            free_saved=25.0,
            gaps=[(JAN, GrowthGap.NOT_LAUNCHED)],
        )
        result = CompareResult(
            lines=[
                CompareLine(
                    key="aws",
                    label="amazon-web-services",
                    provider=CloudProvider.AWS,
                    points=[(FEB, 10.0)],
                    breakdown=[("Servers", 8.0), ("Disk", 2.0)],
                )
            ],
            choices=[RegionChoice(provider=CloudProvider.AWS, regions=["eu-west-3"], label="eu-west-3 (Paris, 0 km)")],
            unit="$/month",
            growth=[growth],
        )

        panel.details.set_result(result)

        page = panel.details.widget(1)
        assert isinstance(page, QTextBrowser)
        text = page.toPlainText()
        assert "1 months (2025-01 to 2025-01): a service of the stage was not launched yet" in text
        assert "Servers" in text
        assert "80%" in text
        assert "25 USD saved" in text

    def test_an_outlier_switches_the_axis_to_logarithmic(self, panel: ComparePanel) -> None:
        panel.generation = 1
        result = CompareResult(
            lines=[
                CompareLine(key="a", label="amazon-web-services", provider=CloudProvider.AWS, points=[(JAN, 1.0)]),
                CompareLine(key="b", label="volcano-engine", provider=CloudProvider.VOLCENGINE, points=[(JAN, 500.0)]),
            ],
            unit="$/month",
        )

        panel._on_outcome(1, panel.controls.query(), ({}, result))

        assert panel.chart.value_log_y
        assert "logarithmic" in panel.drawer.summary.text()


class TestOptimisationView:
    def configuration(self, provider: CloudProvider, kind: ConfigurationKind, rank: int, total: float) -> Configuration:
        return Configuration(
            provider=provider,
            kind=kind,
            rank=rank,
            method=OptimisationMethod.MILP,
            total_usd=total,
            gap=total / 50 - 1,
            items=[
                ConfigurationItem(
                    label="Servers",
                    offer="t4g.medium",
                    region="eu-west-3",
                    quantity=1,
                    unit="instances",
                    unit_usd=total,
                    cost_usd=total,
                )
            ],
        )

    def test_an_optimisation_draws_bars_a_table_and_a_tab_per_provider(self, panel: ComparePanel) -> None:
        pick(panel.controls.mode_box, CompareMode.OPTIMISE.value)
        panel.generation = 1
        result = CompareResult(
            configurations=[
                self.configuration(CloudProvider.AWS, ConfigurationKind.BEST, 1, 50.0),
                self.configuration(CloudProvider.AWS, ConfigurationKind.ALTERNATIVE, 2, 51.0),
                self.configuration(CloudProvider.AWS, ConfigurationKind.MEDIAN, 3, 400.0),
                self.configuration(CloudProvider.AWS, ConfigurationKind.P90, 4, 900.0),
                self.configuration(CloudProvider.OVH, ConfigurationKind.BEST, 1, 45.0),
            ],
            unit="$/month",
            notes=["microsoft-azure: no offer for Database."],
        )

        panel._on_outcome(1, panel.controls.query(), ({}, result))

        assert panel.charts.currentIndex() == 1
        assert [bar[0] for bar in panel.bars.bars] == ["OVHcloud", "Amazon Web Services"], "cheapest best first"
        assert panel.bars.bars[1][3] == 900.0, "the whisker reaches the 90th-percentile pick"
        assert panel.bars.bars[1][6] == 400.0, "the diamond marks the median pick"
        assert panel.table.rowCount() == 5
        titles = [panel.details.tabText(index) for index in range(panel.details.count())]
        assert titles == ["Ranking", "OVHcloud · 45", "Amazon Web Services · 50", "Not optimised (1)"]
        page = panel.details.widget(2)
        assert isinstance(page, QTextBrowser)
        assert "t4g.medium" in page.toPlainText()
        assert "+700%" in page.toPlainText()

    def test_the_optimise_options_reach_the_query(self, controls: CompareControls) -> None:
        pick(controls.mode_box, CompareMode.OPTIMISE.value)
        pick(controls.method_box, OptimisationMethod.SEPARABLE.value)
        controls.alternatives_box.setValue(2)
        controls.lever_actions[FinOpsLever.SPOT].setChecked(False)
        controls.co_locate_box.setChecked(False)

        query = controls.query()

        assert (query.method, query.alternatives, query.co_locate) == (OptimisationMethod.SEPARABLE, 2, False)
        assert FinOpsLever.SPOT not in query.levers
        assert FinOpsLever.COMMITMENTS in query.levers
        assert controls.levers_button.text().endswith(f"({len(FinOpsLever) - 1}/{len(FinOpsLever)})")
        assert "Optimise" in controls.summary()

    def test_the_levers_are_shown_with_what_they_did(self, panel: ComparePanel) -> None:
        best = Configuration(
            provider=CloudProvider.AWS,
            kind="best",
            total_usd=40,
            items=[
                ConfigurationItem(
                    label="Batch",
                    offer="m7g.large",
                    quantity=730,
                    unit_usd=0.03,
                    cost_usd=21.9,
                    levers=["spot"],
                    baseline_usd=73,
                )
            ],
        )
        coverage = [
            LeverCoverage(provider=CloudProvider.AWS, lever="spot", status="used", saved_usd=51.1, detail="Batch"),
            LeverCoverage(provider=CloudProvider.AWS, lever="arm", status="missing", detail="No ARM machine stored."),
        ]
        result = CompareResult(configurations=[best], coverage=coverage, unit="$/month")

        panel.details.set_configurations(result)

        titles = [panel.details.tabText(index) for index in range(panel.details.count())]
        assert "FinOps levers" in titles
        matrix = panel.details.widget(titles.index("FinOps levers"))
        assert isinstance(matrix, QTextBrowser)
        assert "lack the data" in matrix.toPlainText()
        provider = panel.details.widget(2)
        assert isinstance(provider, QTextBrowser)
        assert "No ARM machine stored." in provider.toPlainText()
        assert "spot (-51.10)" in provider.toPlainText()
