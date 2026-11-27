from __future__ import annotations

from datetime import date
from typing import List
from unittest.mock import MagicMock

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from pytestqt.qtbot import QtBot

from analytics.pricing.help_loader import PricingHelpLoader
from gui.analysis.evolution.prices.left_out_summary import LeftOutSummary
from gui.analysis.evolution.prices.price_evolution_controls import PriceEvolutionControls
from gui.analysis.evolution.prices.price_evolution_panel import PriceEvolutionPanel
from gui.analysis.evolution.prices.service_picker import ServicePicker
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from models.cloud.enums import CloudProvider, PriceUnit
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.pricing.enums import LeftOutReason, PriceLineMode
from models.pricing.evolution.evolution_config import EvolutionConfig
from models.pricing.evolution.results.left_out_service import LeftOutService
from models.pricing.evolution.results.price_evolution_line import PriceEvolutionLine
from models.pricing.evolution.results.price_evolution_result import PriceEvolutionResult
from models.pricing.evolution.results.priced_product import PricedProduct

SERVICES = [
    PricedProduct(id=1, provider=CloudProvider.AWS, name="Amazon EC2"),
    PricedProduct(id=2, provider=CloudProvider.AZURE, name="Virtual Machines"),
]


def line(key: str, provider: CloudProvider, equivalent: bool = False) -> PriceEvolutionLine:
    return PriceEvolutionLine(
        key=key,
        label=key,
        provider=provider,
        equivalent=equivalent,
        points=[(date(2026, 1, 31), 0.1), (date(2026, 2, 28), 0.09)],
    )


LEFT_OUT = [
    LeftOutService(provider=CloudProvider.SCALEWAY, name="Instances", reason=LeftOutReason.OTHER_UNIT, detail="month"),
    LeftOutService(provider=CloudProvider.OVH, name="Bare Metal", reason=LeftOutReason.OTHER_UNIT),
    LeftOutService(provider=CloudProvider.GCP, name="Compute Engine", reason=LeftOutReason.OVER_LINES),
]


def profiles(*names: str) -> List[UsageProfile]:
    return [UsageProfile.model_validate({"name": name, "description": f"The {name} workload"}) for name in names]


def panel_of(qtbot: QtBot, loop: StorageLoop) -> PriceEvolutionPanel:
    panel = PriceEvolutionPanel(Theme(), loop, EvolutionConfig())
    qtbot.addWidget(panel)
    return panel


def test_the_picker_searches_and_keeps_its_checks(qtbot: QtBot) -> None:
    picker = ServicePicker(Theme())
    qtbot.addWidget(picker)
    picker.set_services(SERVICES)

    picker.set_picked_ids([2])
    picker.search_box.setText("ec2")
    picker.set_services([*SERVICES, PricedProduct(id=3, provider=CloudProvider.GCP, name="Compute Engine")])

    assert picker.picked_ids() == [2], "a service still offered keeps its check"
    hidden = [picker.values.item(row).isHidden() for row in range(picker.values.count())]  # type: ignore[union-attr]
    assert hidden == [False, True, True], "the search applies to the services offered again"
    assert "Virtual Machines" in picker.text()


def test_the_controls_make_the_query(qtbot: QtBot, offline_loop: StorageLoop) -> None:
    controls = panel_of(qtbot, offline_loop).controls
    controls.set_services(SERVICES)
    controls.set_categories([("virtual-machines", "Virtual machines", 2)], "virtual-machines")
    controls.set_regions(["us-east-1", "westeurope"])

    assert controls.mode_box.currentData() == PriceLineMode.LIKE_FOR_LIKE.value, "like-for-like is the default"
    assert controls.unit_box.findData("other") == controls.unit_box.findData("one-time") == -1
    controls.services.set_picked_ids([1])
    controls.unit_box.setCurrentIndex(controls.unit_box.findData(PriceUnit.VCPU_HOUR.value))
    controls.region_box.setCurrentIndex(controls.region_box.findData("us-east-1"))
    controls.partial_box.setChecked(True)
    assert not controls.partial_box.isEnabled(), "partial matches need the equivalents"
    controls.equivalents_box.setChecked(True)
    controls.mode_box.setCurrentIndex(controls.mode_box.findData(PriceLineMode.DETAIL.value))
    query = controls.query()

    assert controls.partial_box.isEnabled()
    assert (query.product_ids, query.category, query.unit, query.regions) == (
        [1],
        "virtual-machines",
        PriceUnit.VCPU_HOUR,
        ["us-east-1"],
    )
    assert (query.equivalents, query.partial, query.mode, query.providers) == (True, True, PriceLineMode.DETAIL, [])
    assert controls.on_demand_box.toolTip(), "the tooltips come from conf/help.yaml"


def test_a_result_is_drawn_and_a_late_one_dropped(qtbot: QtBot, offline_loop: StorageLoop) -> None:
    panel = panel_of(qtbot, offline_loop)
    result = PriceEvolutionResult(
        mode=PriceLineMode.MEDIAN,
        unit="USD per hour",
        lines=[line("product:1", CloudProvider.AWS), line("product:2", CloudProvider.AZURE, equivalent=True)],
        left_out=LEFT_OUT[:1],
        sources=["amazon-web-services: live prices since 2026-01"],
    )
    old, latest = panel._next("draw"), panel._next("draw")

    panel._on_result(old, result.model_copy(update={"lines": []}))
    panel._on_result(latest, result)

    assert [(drawn.key, drawn.dashed) for drawn in panel.chart.lines] == [("product:1", False), ("product:2", True)]
    assert [drawn.color for drawn in panel.chart.lines] == [
        QColor(Theme.PROVIDER_COLORS[CloudProvider.AWS]).name(),
        QColor(Theme.PROVIDER_COLORS[CloudProvider.AZURE]).name(),
    ]
    assert panel.chart.lines[0].label.endswith("· product:1")
    assert panel.notes.summary.text() == "1 service not drawn"
    assert "Instances (month)" in panel.notes.details.topLevelItem(0).child(0).text(0)  # type: ignore[union-attr]
    assert panel.notes.sources.text() == "History: amazon-web-services: live prices since 2026-01"


def test_several_lines_of_a_provider_take_the_palette(qtbot: QtBot, offline_loop: StorageLoop) -> None:
    panel = panel_of(qtbot, offline_loop)
    result = PriceEvolutionResult(
        mode=PriceLineMode.DETAIL,
        unit="USD per hour",
        lines=[line("a/1", CloudProvider.AWS), line("b/1", CloudProvider.AWS)],
    )

    panel._on_result(panel._next("draw"), result)

    assert [drawn.color for drawn in panel.chart.lines] == PriceEvolutionPanel.PALETTE[:2]
    assert [drawn.label for drawn in panel.chart.lines] == ["a/1", "b/1"], "the prices of one service, unprefixed"


def test_nothing_picked_is_not_drawn(qtbot: QtBot, offline_loop: StorageLoop) -> None:
    panel = panel_of(qtbot, offline_loop)

    panel.controls.draw_button.click()

    assert panel.chart.message == "Pick at least a provider, a service or a usage profile, then Draw."
    assert "draw" not in panel.requests
    assert panel.controls.draw_button.isEnabled()
    assert panel.controls.services.values.item(0) is None
    assert panel.controls.region_box.itemData(0) == ""
    assert panel.controls.category_box.currentData(Qt.ItemDataRole.UserRole) == ""


@pytest.fixture
def summary(qtbot: QtBot) -> LeftOutSummary:
    built = LeftOutSummary(Theme(), PricingHelpLoader().load())
    qtbot.addWidget(built)
    return built


def test_the_summary_counts_the_services_not_drawn_and_folds_them(summary: LeftOutSummary) -> None:
    summary.show_result("A message.", ["scaleway: live prices since 2026-01"], LEFT_OUT)

    assert summary.summary.text() == "3 services not drawn"
    assert summary.details.isHidden(), "the details are folded by default"
    assert not summary.toggle.isHidden()
    assert (summary.message.text(), summary.message.isHidden()) == ("A message.", False)
    summary.toggle.click()
    assert not summary.details.isHidden()
    assert summary.toggle.text() == "Hide"
    summary.toggle.click()
    assert summary.details.isHidden()
    assert summary.toggle.text() == "Details"


def test_the_details_group_the_services_by_reason(summary: LeftOutSummary) -> None:
    summary.show_result("", [], LEFT_OUT)

    groups = [summary.details.topLevelItem(index) for index in range(summary.details.topLevelItemCount())]

    assert [group.text(0) for group in groups if group is not None] == [
        "No price in the unit compared (2)",
        "Beyond the lines drawn (1)",
    ]
    first = groups[0]
    assert first is not None
    children = [first.child(index).text(0) for index in range(first.childCount())]  # type: ignore[union-attr]
    assert children[0].endswith("Bare Metal"), "by provider, then name"
    assert children[1].endswith("Instances (month)"), "the detail precises the reason"
    assert first.toolTip(0).startswith("These services have no price in the unit compared")


def test_an_empty_result_hides_the_summary(summary: LeftOutSummary) -> None:
    summary.show_result("", [], LEFT_OUT)

    summary.show_result("", [], [])

    assert [widget.isHidden() for widget in (summary.summary, summary.toggle, summary.details)] == [True] * 3
    assert summary.details.topLevelItemCount() == 0
    assert (summary.message.isHidden(), summary.sources.isHidden()) == (True, True)


def test_a_providers_next_lines_take_shades_of_its_colour(qtbot: QtBot, offline_loop: StorageLoop) -> None:
    panel = panel_of(qtbot, offline_loop)
    result = PriceEvolutionResult(
        mode=PriceLineMode.LIKE_FOR_LIKE,
        unit="USD per hour",
        lines=[line("a", CloudProvider.AWS), line("b", CloudProvider.AWS), line("c", CloudProvider.AZURE)],
    )

    colors = panel._colors(result)
    detail = panel._colors(result.model_copy(update={"mode": PriceLineMode.DETAIL}))

    aws = QColor(Theme.PROVIDER_COLORS[CloudProvider.AWS])
    assert colors[0] == aws.name()
    assert colors[1] == aws.lighter(PriceEvolutionPanel.SHADES[1]).name()
    assert colors[1] != colors[0]
    assert colors[2] == QColor(Theme.PROVIDER_COLORS[CloudProvider.AZURE]).name()
    assert detail == PriceEvolutionPanel.PALETTE[:3]


def test_picking_a_profile_disables_the_service_pickers(qtbot: QtBot) -> None:
    controls = PriceEvolutionControls(Theme(), PricingHelpLoader().load())
    qtbot.addWidget(controls)
    controls.equivalents_box.setChecked(True)

    controls.set_profiles(profiles("Web shop", "Data lake"))
    controls.profile_box.setCurrentIndex(controls.profile_box.findData("Data lake"))

    pickers = (controls.category_box, controls.services, controls.unit_box, controls.equivalents_box, controls.mode_box)
    assert not any(widget.isEnabled() for widget in pickers)
    assert not controls.partial_box.isEnabled()
    assert controls.profile_box.toolTip() == "The Data lake workload"
    assert controls.query().profile == "Data lake"
    controls.set_profiles(profiles("Data lake", "Archive"))
    assert controls.profile() == "Data lake", "a profile still offered stays picked"
    controls.set_profiles(profiles("Archive"))
    assert (controls.profile(), controls.query().profile) == ("", None)
    assert all(widget.isEnabled() for widget in pickers)
    assert controls.partial_box.isEnabled(), "the equivalents are still checked"


def test_a_profile_alone_is_drawn_and_its_result_kept(qtbot: QtBot, offline_loop: StorageLoop) -> None:
    panel = panel_of(qtbot, offline_loop)
    submit = MagicMock()
    panel.loop.submit = submit  # type: ignore[method-assign]
    panel.set_profiles(profiles("Web shop"))
    panel.controls.profile_box.setCurrentIndex(1)

    panel.draw()
    read, remember, _ = submit.call_args.args
    assert read.args[0].profile == "Web shop"
    assert panel.chart.message.startswith("Pricing the profile")
    remember(
        PriceEvolutionResult(mode=PriceLineMode.LIKE_FOR_LIKE, lines=[line("profile:scaleway", CloudProvider.SCALEWAY)])
    )
    panel.draw()

    assert submit.call_count == 1, "the result read is drawn again without reading"
    assert [drawn.key for drawn in panel.chart.lines] == ["profile:scaleway"]
    panel.set_profiles(profiles("Web shop"))
    assert panel.results == {}, "new profiles forget the results"
