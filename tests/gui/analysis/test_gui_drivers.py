from __future__ import annotations

import asyncio
import csv
from datetime import date
from pathlib import Path
from typing import List
from unittest.mock import AsyncMock, MagicMock

import numpy
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from pytestqt.qtbot import QtBot

from analytics.drivers.catalog.metric_catalog_loader import MetricCatalogLoader
from analytics.drivers.driver_analysis import DriverAnalysis
from gui.analysis.analysis_view import AnalysisView
from gui.analysis.drivers.charts.driver_scatter_grid import DriverScatterGrid
from gui.analysis.drivers.controls.driver_controls import DriverControls
from gui.analysis.drivers.drivers_panel import DriversPanel
from gui.analysis.drivers.notes.help_chip import HelpChip
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.storage_bridge.storage_loop import StorageLoop
from gui.theme import Theme
from gui.widgets.compact_combo import CompactCombo
from models.cloud.enums import CloudProvider
from models.drivers.enums import (
    DriverCard,
    DriverRole,
    DriverScope,
    DriverWarningKind,
    MetricSource,
    ProviderMetric,
    WarningSeverity,
)
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.metrics.metric_coverage import MetricCoverage
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.drivers.query.driver_query import DriverQuery
from models.markets.charts.chart_line import ChartLine
from storage.exception import StorageReadError
from storage.storage import Storage

PROVIDERS: List[CloudProvider] = list(CloudProvider)


@pytest.fixture(scope="module")
def catalog() -> MetricCatalog:
    return MetricCatalogLoader().load()


def planted(source: MetricSource = MetricSource.DERIVED) -> List[ProviderMetricValue]:
    """Revenue following the capital expenditure, the regions unrelated, for 30 providers."""
    generator = numpy.random.default_rng(9)
    values: List[ProviderMetricValue] = []
    for provider in PROVIDERS[:30]:
        capex = float(numpy.exp(generator.normal()))
        for metric, value in (
            (ProviderMetric.CAPEX, capex),
            (ProviderMetric.REGIONS, float(generator.integers(1, 40))),
            (ProviderMetric.REVENUE, capex**2 * float(numpy.exp(0.2 * generator.normal()))),
        ):
            values.append(
                ProviderMetricValue(provider=provider, period="2026Q2", metric=metric, value=value, source=source)
            )
    return values


def query() -> DriverQuery:
    return DriverQuery(
        target=ProviderMetric.REVENUE, criteria=[ProviderMetric.REGIONS, ProviderMetric.CAPEX], bootstrap=100
    )


class TestDriverControls:
    def test_the_defaults_and_the_query(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)

        queries = controls.queries()

        assert len(queries) == 1
        built = queries[0]
        assert built.target is catalog.targets()[0].metric
        assert set(built.criteria) <= set(DriverControls.DEFAULT_CRITERIA)
        assert built.target not in built.criteria
        assert built.scope is DriverScope.CROSS_SECTION
        assert built.lag == 0
        assert not controls.lag_box.isEnabled()
        others = len(controls.criteria) - DriverControls.SHOWN_NAMES
        assert controls.criteria_button.text().startswith(f"Criteria: {catalog.label(controls.criteria[0])}, ")
        assert controls.criteria_button.text().endswith(f" +{others} ▾")
        assert controls.targets_button.text() == f"Targets: {catalog.label(built.target)} ▾"

    def test_a_target_is_left_out_of_its_own_run_only(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)

        controls.set_targets([ProviderMetric.PRODUCTS, ProviderMetric.REVENUE])
        controls.set_checked([ProviderMetric.PRODUCTS, ProviderMetric.CAPEX], [ProviderMetric.PRODUCTS])

        products, revenue = controls.queries()
        assert (products.target, products.criteria, products.controls) == (
            ProviderMetric.PRODUCTS,
            [ProviderMetric.CAPEX],
            [],
        )
        assert (revenue.target, revenue.criteria, revenue.controls) == (
            ProviderMetric.REVENUE,
            [ProviderMetric.PRODUCTS, ProviderMetric.CAPEX],
            [ProviderMetric.PRODUCTS],
        )
        assert controls.targets_button.text() == "Targets: Catalogue size, Revenue (share × market) ▾"

    def test_a_target_whose_only_criterion_is_itself_has_no_run(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)

        controls.set_targets([ProviderMetric.PRODUCTS])
        controls.set_checked([ProviderMetric.PRODUCTS])

        assert controls.queries() == []
        assert not controls.run_button.isEnabled()

    def test_a_panel_takes_the_lag_and_the_controls(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)
        controls.scope_box.setCurrentIndex(1)
        controls.lag_box.setValue(3)
        controls.set_checked([ProviderMetric.CAPEX], [ProviderMetric.PRODUCTS])

        built = controls.queries()[0]

        assert built.scope is DriverScope.PANEL
        assert built.lag == 3
        assert built.criteria == [ProviderMetric.CAPEX]
        assert built.controls == [ProviderMetric.PRODUCTS]

    def test_no_criterion_disables_the_run(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)

        controls.set_checked([])

        assert controls.queries() == []
        assert not controls.run_button.isEnabled()

    def test_the_criteria_and_the_controls_are_capped(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)
        metrics = [definition.metric for definition in catalog.definitions]

        controls.apply(DriverRole.CONTROL, metrics[:6])
        controls.apply(DriverRole.CRITERION, metrics[:30])
        controls.apply(DriverRole.TARGET, [definition.metric for definition in catalog.targets()])

        assert controls.controls == metrics[: DriverControls.MAX_CONTROLS]
        assert len(controls.criteria) == DriverControls.MAX_CRITERIA
        assert len(controls.targets) == len(catalog.targets()), "the targets have no limit: one run each"


class TestDriversPanel:
    def test_a_run_is_submitted_then_shown(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        loop = MagicMock()
        panel = DriversPanel(Theme(), loop, catalog)
        qtbot.addWidget(panel)
        panel.controls.set_checked([ProviderMetric.REGIONS, ProviderMetric.CAPEX])
        panel.controls.set_targets([ProviderMetric.REVENUE])
        panel.bridge.refresh = AsyncMock(return_value=0)  # type: ignore[method-assign]
        panel.home_markets.refresh = AsyncMock(return_value=0)  # type: ignore[method-assign]

        panel.controls.run_button.click()

        assert loop.submit.call_count == 1
        assert not panel.controls.run_button.isEnabled()
        job, on_done, _ = loop.submit.call_args.args
        storage = MagicMock()
        storage.refresh_metrics = AsyncMock(return_value=90)
        storage.metrics.list = AsyncMock(return_value=planted())
        outcomes = asyncio.run(job(storage))
        storage.refresh_metrics.assert_awaited_once()
        panel.bridge.refresh.assert_awaited_once()
        on_done(outcomes)

        result, _ = outcomes[0]
        assert panel.target_tabs.isHidden(), "a single target needs no tab"
        assert not panel.stale
        assert result.coefficients[0].criterion is ProviderMetric.CAPEX
        assert next(bar[0] for bar in panel.importance_chart.bars) == "Capital expenditure"
        assert len(panel.correlation_chart.bars) == 2
        assert panel.correlation_chart.bars[0][0].endswith("**")
        assert len(panel.scatters.charts[0].points) == 30
        assert panel.table.rowCount() == 2
        assert f"Predominant: {catalog.label(ProviderMetric.CAPEX)}" in panel.summary.text()
        assert panel.controls.export_button.isEnabled()
        assert panel.controls.run_button.isEnabled()

    def test_the_scatter_switches_between_log_and_natural_scale(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        analysis = DriverAnalysis(catalog)
        values = planted()
        panel._on_outcome(0, [(analysis.run(query(), values), analysis.panel.build(query(), values))])
        capex = {value.provider: value.value for value in values if value.metric is ProviderMetric.CAPEX}
        assert panel.scale_button.isChecked()
        logged = {provider: x for provider, _, x, _ in panel.scatters.charts[0].points}
        assert panel.scatters.charts[0].x_label == f"log {catalog.label(ProviderMetric.CAPEX)}"

        panel.scale_button.setChecked(False)

        natural = {provider: x for provider, _, x, _ in panel.scatters.charts[0].points}
        assert natural == pytest.approx(capex)
        assert logged != pytest.approx(capex)
        assert panel.scatters.charts[0].x_label == catalog.label(ProviderMetric.CAPEX)
        assert panel.scatters.charts[0].y_label == catalog.label(ProviderMetric.REVENUE)
        panel.scale_button.setChecked(True)
        assert {provider: x for provider, _, x, _ in panel.scatters.charts[0].points} == pytest.approx(logged)

    def test_the_scale_without_a_result_does_nothing(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)

        panel.scale_button.setChecked(False)

        assert panel.scatters.charts == []
        assert not panel.scatters.message.isHidden()

    def test_a_late_answer_of_an_older_run_is_dropped(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        outcome = (
            DriverAnalysis(catalog).run(query(), planted()),
            DriverAnalysis(catalog).panel.build(query(), planted()),
        )
        panel.generation = 2

        panel._on_outcome(1, [outcome])

        assert panel.outcome is None
        assert panel.table.rowCount() == 0

    def test_the_warnings_are_shown(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        few = [value for value in planted() if value.provider in PROVIDERS[:3]]
        analysis = DriverAnalysis(catalog)
        panel.measures = few

        panel._on_outcome(0, [(analysis.run(query(), few), analysis.panel.build(query(), few))])

        assert not panel.caveats.isHidden()
        kinds = [warning.kind for warning in panel.caveats.warnings]
        assert kinds[0] is DriverWarningKind.REGRESSION_SKIPPED, "the blocking warnings first"
        assert DriverWarningKind.FEW_PROVIDERS in kinds
        assert any("Only 3 providers" in chip.toolTip() for chip in panel.caveats.chips)
        assert panel.caveats.caption.text() == f"Caveats ({len(kinds)})"
        assert panel.importance_chart.bars == []
        assert "No regression" in panel.summary.text()
        assert "3 observations cannot fit even one criterion" in panel.importance_chart.message, "the real reason"
        assert panel.coefficient_chart.message == panel.importance_chart.message

    def test_a_target_without_any_measure_says_so(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        values = [value for value in planted() if value.metric is not ProviderMetric.REVENUE]
        analysis = DriverAnalysis(catalog)
        panel.measures = values

        panel._on_outcome(0, [(analysis.run(query(), values), analysis.panel.build(query(), values))])

        assert f"Nothing is stored for {catalog.label(ProviderMetric.REVENUE)} yet" in panel.importance_chart.message
        assert "manual-metrics.yaml" in panel.summary.text()

    def test_the_observations_are_exported(self, qtbot: QtBot, catalog: MetricCatalog, tmp_path: Path) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        assert panel.export(tmp_path / "none.csv") is None
        analysis = DriverAnalysis(catalog)
        panel._on_outcome(0, [(analysis.run(query(), planted()), analysis.panel.build(query(), planted()))])

        written = panel.export(tmp_path / "drivers.csv")

        assert written == tmp_path / "drivers.csv"
        with written.open(encoding="utf-8") as file:
            rows = list(csv.reader(file))
        assert rows[0] == [
            "provider",
            "period",
            *(
                catalog.label(metric)
                for metric in (ProviderMetric.REVENUE, ProviderMetric.REGIONS, ProviderMetric.CAPEX)
            ),
        ]
        assert len(rows) == 31
        assert rows[1][1] == "2026Q2"

    def test_refresh_marks_the_metrics_stale(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        panel.stale = False

        panel.refresh()

        assert panel.stale


class TestAnalysisViewDrivers:
    def test_one_card_holds_the_controls_and_every_view(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        card = view.drivers_card

        assert view.drivers_section.key == "analysis/drivers"
        assert view.drivers_section.title() == "Rise drivers"
        assert card.controls is view.drivers
        assert card.view_keys() == [view.value for view in DriverCard]
        assert card.body_of(DriverCard.CORRELATIONS.value) is view.drivers.correlation_chart
        assert card.body_of(DriverCard.METRICS.value) is view.drivers.metrics_table
        assert card.body_of(DriverCard.RESULTS.value).isAncestorOf(view.drivers.table), "every figure kept"
        assert card.body_of(DriverCard.OVERVIEW.value).isAncestorOf(view.drivers.caveats), "the warnings"
        assert not any(section.key.startswith("analysis/drivers-") for section in view.sections.sections)
        card.select(DriverCard.SCATTER.value)
        assert card.views.tools.currentWidget() is view.drivers.scale_button
        window = view.drivers_section.open_window()
        assert window is not None
        assert view.drivers.correlation_chart.window() is window, "the whole card widens"
        window.close_button.click()
        assert view.drivers.correlation_chart.window() is not window
        view.refresh()
        assert view.drivers.stale
        for key in card.view_keys():
            card.select(key)
            assert card.minimumSizeHint().height() <= 760, f"the {key} view fits on the screen"


@pytest.mark.db
class TestDriversOnTheDatabase:
    async def test_a_run_reads_the_stored_metrics(
        self, qtbot: QtBot, storage: Storage, gui_loop: StorageLoop, catalog: MetricCatalog
    ) -> None:
        await storage.metrics.upsert(planted(MetricSource.EDGAR))
        panel = DriversPanel(Theme(), gui_loop, catalog)
        qtbot.addWidget(panel)
        panel.controls.set_targets([ProviderMetric.REVENUE])
        panel.controls.set_checked([ProviderMetric.REGIONS, ProviderMetric.CAPEX])

        panel.run()

        qtbot.waitUntil(lambda: panel.outcome is not None, timeout=20_000)
        assert panel.outcome is not None
        result, _ = panel.outcome
        assert result.observations == 30
        assert result.coefficients[0].criterion is ProviderMetric.CAPEX
        assert not panel.stale


class TestRoleLegend:
    def test_the_legend_follows_the_pickers(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        panel.controls.set_targets([ProviderMetric.REVENUE])

        panel.controls.set_checked(
            [ProviderMetric.REGIONS, ProviderMetric.CAPEX, ProviderMetric.AGE], [ProviderMetric.PRODUCTS]
        )

        chips = panel.legend.chips
        assert list(chips) == [
            DriverRole.TARGET,
            DriverRole.CRITERION,
            DriverRole.CONTROL,
            DriverRole.SCOPE,
            DriverRole.LAG,
            DriverRole.PROVIDERS,
            DriverRole.PERIOD,
        ]
        assert chips[DriverRole.TARGET].value == catalog.label(ProviderMetric.REVENUE)
        assert chips[DriverRole.CRITERION].value.startswith("3 · ")
        assert chips[DriverRole.CRITERION].value.endswith(" +1")
        assert chips[DriverRole.CONTROL].value == f"1 · {catalog.label(ProviderMetric.PRODUCTS)}"
        assert chips[DriverRole.LAG].dimmed
        assert "Not used by the analysis picked" in chips[DriverRole.LAG].toolTip()
        assert catalog.label(ProviderMetric.AGE) in chips[DriverRole.CRITERION].toolTip()
        assert "Spearman" in chips[DriverRole.CRITERION].toolTip()

    def test_a_panel_uses_the_lag(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)

        panel.controls.scope_box.setCurrentIndex(1)
        panel.controls.lag_box.setValue(3)

        lag = panel.legend.chips[DriverRole.LAG]
        assert (lag.value, lag.dimmed) == ("3 quarters", False)
        assert panel.legend.chips[DriverRole.SCOPE].value == "every quarter (panel)"

    def test_clicking_a_chip_opens_its_picker(
        self, qtbot: QtBot, catalog: MetricCatalog, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        opened: List[DriverRole] = []
        monkeypatch.setattr(panel.controls, "open_picker", opened.append)

        for role in (DriverRole.CRITERION, DriverRole.LAG):
            chip = panel.legend.chips[role]
            qtbot.mouseClick(chip, Qt.MouseButton.LeftButton)

        assert opened == [DriverRole.CRITERION, DriverRole.LAG]

    def test_opening_the_lag_switches_to_a_panel(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)

        panel.controls.open_picker(DriverRole.LAG)

        assert panel.controls.selection()[3] is DriverScope.PANEL
        assert panel.controls.lag_box.isEnabled()


class TestWarningBoard:
    def test_clicking_a_warning_highlights_its_criteria(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        values = planted() + [
            ProviderMetricValue(provider=provider, period="2026Q2", metric=ProviderMetric.AGE, value=1.0 + index)
            for index, provider in enumerate(PROVIDERS[:5])
        ]
        three = DriverQuery(
            target=ProviderMetric.REVENUE,
            criteria=[ProviderMetric.REGIONS, ProviderMetric.CAPEX, ProviderMetric.AGE],
            bootstrap=0,
        )
        analysis = DriverAnalysis(catalog)
        panel._on_outcome(0, [(analysis.run(three, values), analysis.panel.build(three, values))])
        index = next(
            position
            for position, warning in enumerate(panel.caveats.warnings)
            if warning.kind is DriverWarningKind.MISSING_VALUES
        )
        chip = panel.caveats.chips[index]

        qtbot.mouseClick(chip, Qt.MouseButton.LeftButton)

        picked = {panel.table.item(index.row(), 0).text() for index in panel.table.selectionModel().selectedRows()}  # type: ignore[union-attr]
        assert catalog.label(ProviderMetric.AGE) in picked
        assert chip.selected
        assert "What to do:" in chip.toolTip()
        qtbot.mouseClick(chip, Qt.MouseButton.LeftButton)
        assert not chip.selected
        assert panel.table.selectionModel().selectedRows() == []

    def test_no_caveat_is_said(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        assert panel.caveats.isHidden(), "nothing before a run"

        panel.caveats.show_warnings([])

        (chip,) = panel.caveats.chips
        assert chip.title == "No caveat"
        assert not panel.caveats.isHidden()

    def test_an_error_is_shown_as_blocking(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)

        panel._on_error(StorageReadError("provider metrics", "connection refused"))

        (chip,) = panel.caveats.chips
        assert chip.title == "Error"
        assert "connection refused" in chip.toolTip()
        assert chip.accent == Theme().warning_color(WarningSeverity.BLOCKING)


class TestHelpChip:
    def test_hover_click_and_size(self, qtbot: QtBot) -> None:
        chip = HelpChip(Theme(), Theme().driver_role_color(DriverRole.TARGET), "◎", "Target")
        qtbot.addWidget(chip)
        chip.set_content("Revenue", "<qt>Explained</qt>")
        chip.show()
        clicks: List[bool] = []
        chip.clicked.connect(lambda: clicks.append(True))

        qtbot.mouseClick(chip, Qt.MouseButton.LeftButton)
        chip.enterEvent(None)
        hovered = chip.hovered
        chip.leaveEvent(None)

        assert clicks == [True]
        assert hovered
        assert not chip.hovered
        assert chip.sizeHint().width() > chip.fontMetrics().horizontalAdvance("Target Revenue")
        assert chip.toolTip() == "<qt>Explained</qt>"
        assert not chip.grab().isNull()


class TestColumnGuide:
    def test_every_column_is_explained_right_of_the_table(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)

        guide = panel.guide

        assert len(guide.entries) == panel.table.columnCount() == len(DriversPanel.COLUMNS)
        header = panel.table.horizontalHeaderItem(1)
        assert header is not None
        assert header.text() == "Share of R²"
        assert "How to read it:" in header.toolTip()
        assert "Shapley" in guide.entries[1].text()
        assert "How to read it:" in guide.entries[1].toolTip()

    def test_clicking_an_entry_selects_its_column(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        analysis = DriverAnalysis(catalog)
        panel._on_outcome(0, [(analysis.run(query(), planted()), analysis.panel.build(query(), planted()))])
        panel.show()
        entry = panel.guide.entries[5]

        qtbot.mouseClick(entry, Qt.MouseButton.LeftButton)

        selection = panel.table.selectionModel()
        assert selection is not None
        assert {index.column() for index in selection.selectedIndexes()} == {5}
        assert len(selection.selectedIndexes()) == panel.table.rowCount()
        assert entry.property("active") is True
        qtbot.mouseClick(entry, Qt.MouseButton.LeftButton)
        assert selection.selectedIndexes() == []
        assert panel.guide.active is None

    def test_the_table_fits_its_columns(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)

        columns = sum(panel.table.columnWidth(column) for column in range(panel.table.columnCount()))

        assert columns <= panel.table.width() <= columns + 12


class TestScatterGrid:
    def test_one_chart_per_criterion_the_most_predominant_first(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        analysis = DriverAnalysis(catalog)
        three = DriverQuery(
            target=ProviderMetric.REVENUE,
            criteria=[ProviderMetric.REGIONS, ProviderMetric.CAPEX, ProviderMetric.AGE],
            bootstrap=0,
        )

        panel._on_outcome(0, [(analysis.run(three, planted()), analysis.panel.build(three, planted()))])

        charts = panel.scatters.charts
        assert [chart.x_label for chart in charts] == [
            f"log {catalog.label(ProviderMetric.CAPEX)}",
            f"log {catalog.label(ProviderMetric.REGIONS)}",
            f"log {catalog.label(ProviderMetric.AGE)}",
        ]
        assert charts[0].title.startswith(catalog.label(ProviderMetric.CAPEX))
        assert charts[0].title.endswith("of R²")
        assert charts[2].points == []
        assert charts[2].title.endswith("not correlated")
        assert charts[0].y_range is not None
        assert {chart.y_range for chart in charts} == {charts[0].y_range}, "a shared target axis"

    def test_the_grid_flows_with_its_width(self, qtbot: QtBot) -> None:
        theme = Theme()
        grid = DriverScatterGrid(theme)
        qtbot.addWidget(grid)
        points = [(PROVIDERS[index], "2026Q2", float(index), float(index)) for index in range(5)]
        grid.set_panels(
            [(f"c{index}", f"c{index}", points) for index in range(5)], "target", QColor("blue"), QColor("red")
        )

        grid.show()
        grid.resize(800, 600)
        narrow = grid.columns
        grid.resize(1900, 600)

        assert narrow == 2
        assert grid.columns == 5
        layout = grid.grid
        assert layout.getItemPosition(layout.indexOf(grid.charts[4])) == (0, 4, 1, 1)
        assert all(chart.minimumHeight() == DriverScatterGrid.CHART_HEIGHT for chart in grid.charts), "one row fits"
        grid.set_panels([], "target", QColor("blue"), QColor("red"), "Nothing to plot.")
        assert grid.charts == []
        assert grid.message.text() == "Nothing to plot."

    def test_a_run_draws_the_coefficients_and_the_overview(
        self, qtbot: QtBot, offline_loop: StorageLoop, catalog: MetricCatalog
    ) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)
        analysis = DriverAnalysis(catalog)
        result = analysis.run(query(), planted())

        view.drivers._on_outcome(0, [(result, analysis.panel.build(query(), planted()))])

        assert len(view.drivers.coefficient_chart.rows) == len(result.coefficients)
        assert view.drivers.overview.tiles, "the observations, providers and fits"
        texts = view.drivers.overview.texts()
        assert texts, "the findings"
        assert set(view.drivers.overview.links) <= {card.value for card in DriverCard} | {""}
        view.drivers.overview.view_requested.emit(DriverCard.COEFFICIENTS.value)
        assert view.drivers_card.current_key() == DriverCard.COEFFICIENTS.value

    def test_the_charts_widen_together(self, qtbot: QtBot, offline_loop: StorageLoop, catalog: MetricCatalog) -> None:
        view = AnalysisView(Theme(), offline_loop)
        qtbot.addWidget(view)
        analysis = DriverAnalysis(catalog)
        view.drivers._on_outcome(0, [(analysis.run(query(), planted()), analysis.panel.build(query(), planted()))])
        section = view.drivers_section

        window = section.open_window()

        assert window is not None
        assert section.body is view.drivers_card
        assert view.drivers.scatters.window() is window
        assert all(chart.window() is window for chart in view.drivers.scatters.charts)
        window.close_button.click()
        assert view.drivers.scatters.window() is not window


class TestDriverTooltips:
    def test_every_target_criterion_control_and_scope_explains_itself(
        self, qtbot: QtBot, catalog: MetricCatalog
    ) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        controls = panel.controls
        roles = (DriverRole.TARGET, DriverRole.CRITERION, DriverRole.CONTROL)
        pickers = {role: controls.picker(role) for role in roles}
        for dialog in pickers.values():
            qtbot.addWidget(dialog)
        tips = {
            role: {metric: item.toolTip(0) for metric, item in dialog.tree.items.items()}
            for role, dialog in pickers.items()
        }
        scopes = [
            str(controls.scope_box.itemData(index, Qt.ItemDataRole.ToolTipRole))
            for index in range(controls.scope_box.count())
        ]

        assert len(tips[DriverRole.TARGET]) == len(catalog.targets())
        assert len(tips[DriverRole.CRITERION]) == len(tips[DriverRole.CONTROL]) == len(catalog.definitions)
        everything = [tip for role_tips in tips.values() for tip in role_tips.values()]
        assert all("Transformed:" in tip and "Source:" in tip and "How to read it:" in tip for tip in everything)
        assert all(tip.startswith("<qt>") and len(tip) > 60 for tip in scopes)
        assert "quarters the criteria lead" in controls.lag_box.toolTip()
        assert "Criteria common to every provider" in tips[DriverRole.CRITERION][ProviderMetric.CONTEXT_DRAM_HHI]

    def test_the_run_tooltip_says_what_will_be_computed(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        controls = panel.controls
        controls.set_targets([ProviderMetric.STOCK_VALUE])
        controls.set_checked([ProviderMetric.USAGE_SEARCH, ProviderMetric.HOME_FX_CHANGE], [ProviderMetric.AGE])

        latest = controls.run_button.toolTip()
        controls.scope_box.setCurrentIndex(controls.scope_box.findData(DriverScope.PANEL.value))
        controls.lag_box.setValue(2)
        panel_tip = controls.run_button.toolTip()

        assert "Explain</b> Stock value" in latest
        assert "With 2 criteria:</b> Search usage share (world), Home currency change against USD" in latest
        assert "Held constant:</b> Age" in latest
        assert "Lag:" not in latest
        assert "the criteria 2 quarters before the target" in panel_tip
        assert "Checked (2):" in controls.criteria_button.toolTip()

    def test_the_stored_coverage_reaches_the_tooltips(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        loop = MagicMock()
        panel = DriversPanel(Theme(), loop, catalog)
        qtbot.addWidget(panel)

        panel.refresh()
        job, on_done, _ = loop.submit.call_args.args
        storage = MagicMock()
        storage.metrics.coverage = AsyncMock(
            return_value=[
                MetricCoverage(
                    metric=ProviderMetric.USAGE_SEARCH,
                    providers=6,
                    first="2009Q1",
                    last="2026Q4",
                    observations=420,
                    sources=[MetricSource.STATCOUNTER],
                )
            ]
        )
        on_done(asyncio.run(job(storage)))

        dialog = panel.controls.picker(DriverRole.CRITERION)
        qtbot.addWidget(dialog)
        usage = dialog.tree.items[ProviderMetric.USAGE_SEARCH]
        assert "Stored:</b> 6 providers, 2009Q1 to 2026Q4, 420 measures (statcounter)" in usage.toolTip(0)
        assert usage.text(1) == "6 prov. · 2009Q1 to 2026Q4"
        age = dialog.tree.items[ProviderMetric.AGE]
        assert "nothing yet" in age.toolTip(0)
        assert age.text(1) == "not stored yet"


class TestSeveralTargets:
    def test_each_target_gets_a_run_a_tab_and_a_column_of_the_comparison(
        self, qtbot: QtBot, catalog: MetricCatalog
    ) -> None:
        loop = MagicMock()
        panel = DriversPanel(Theme(), loop, catalog)
        qtbot.addWidget(panel)
        values = planted()
        values += [
            ProviderMetricValue(
                provider=value.provider, period=value.period, metric=ProviderMetric.PRODUCTS, value=3 * value.value + 1
            )
            for value in planted()
            if value.metric is ProviderMetric.REGIONS
        ]
        panel.controls.set_targets([ProviderMetric.REVENUE, ProviderMetric.PRODUCTS])
        panel.controls.set_checked([ProviderMetric.REGIONS, ProviderMetric.CAPEX])
        panel.bridge.refresh = AsyncMock(return_value=0)  # type: ignore[method-assign]
        panel.home_markets.refresh = AsyncMock(return_value=0)  # type: ignore[method-assign]
        requested: List[str] = []
        panel.comparison.view_requested.connect(requested.append)

        panel.run()
        job, on_done, _ = loop.submit.call_args.args
        storage = MagicMock()
        storage.refresh_metrics = AsyncMock(return_value=0)
        storage.metrics.list = AsyncMock(return_value=values)
        outcomes = asyncio.run(job(storage))
        on_done(outcomes)

        assert [result.query.target for result, _ in outcomes] == [ProviderMetric.REVENUE, ProviderMetric.PRODUCTS]
        storage.metrics.list.assert_awaited_once()
        assert not panel.target_tabs.isHidden()
        assert [panel.target_tabs.tabText(index) for index in range(panel.target_tabs.count())] == [
            catalog.label(ProviderMetric.REVENUE),
            catalog.label(ProviderMetric.PRODUCTS),
        ]
        table = panel.comparison.table
        assert (table.rowCount(), table.columnCount()) == (2, 2)
        regions_products = table.item(0, 1)
        assert regions_products is not None
        assert regions_products.text().startswith("+1.00")
        assert regions_products.text().endswith("**")
        assert panel.outcome is outcomes[0]

        assert catalog.label(ProviderMetric.REGIONS) in panel.comparison.criterion_card.toPlainText(), "first cell"
        header = table.verticalHeaderItem(0)
        assert header is not None
        assert "How to read it:" in header.toolTip()
        table.setCurrentCell(0, 1)
        assert catalog.label(ProviderMetric.PRODUCTS) in panel.comparison.target_card.toPlainText()
        assert panel.target_tabs.currentIndex() == 0, "a click only defines"

        table.cellDoubleClicked.emit(0, 1)

        assert panel.target_tabs.currentIndex() == 1
        assert panel.outcome is outcomes[1]
        assert requested == [DriverCard.RESULTS.value]
        assert panel.summary.text().startswith(catalog.label(ProviderMetric.PRODUCTS))


def coverage() -> List[MetricCoverage]:
    return [
        MetricCoverage(
            metric=ProviderMetric.REVENUE,
            providers=30,
            first="2024Q1",
            last="2026Q2",
            observations=100,
            sources=[MetricSource.DERIVED],
        )
    ]


def over_time() -> List[ProviderMetricValue]:
    """Revenue following the capital expenditure at each of 6 quarters, for 12 providers."""
    generator = numpy.random.default_rng(4)
    values: List[ProviderMetricValue] = []
    for provider in PROVIDERS[:12]:
        for period in ("2024Q1", "2024Q2", "2024Q3", "2024Q4", "2025Q1", "2025Q2"):
            capex = float(numpy.exp(generator.normal()))
            for metric, value in (
                (ProviderMetric.CAPEX, capex),
                (ProviderMetric.REGIONS, float(generator.integers(1, 40))),
                (ProviderMetric.REVENUE, capex**2 * float(numpy.exp(0.2 * generator.normal()))),
            ):
                values.append(ProviderMetricValue(provider=provider, period=period, metric=metric, value=value))
    return values


class TestReachControls:
    def controls(self, qtbot: QtBot, catalog: MetricCatalog) -> DriverControls:
        controls = DriverControls(catalog)
        qtbot.addWidget(controls)
        controls.set_targets([ProviderMetric.REVENUE])
        controls.set_checked([ProviderMetric.REGIONS, ProviderMetric.CAPEX])
        return controls

    def pick(self, box: CompactCombo, quarter: str) -> None:
        box.setCurrentIndex(box.findData(quarter))

    def test_by_default_every_provider_and_quarter_are_read_statically(
        self, qtbot: QtBot, catalog: MetricCatalog
    ) -> None:
        (query_,) = self.controls(qtbot, catalog).queries()

        assert (query_.providers, query_.start, query_.end, query_.dynamic) == ([], None, None, False)

    def test_the_time_frame_offers_the_quarters_stored_for_the_picks(
        self, qtbot: QtBot, catalog: MetricCatalog
    ) -> None:
        controls = self.controls(qtbot, catalog)
        assert controls.start_box.count() == 1, "only First before the coverage is read"

        controls.tooltips.set_coverage(coverage())
        controls.refresh_tooltips()

        assert controls.start_box.itemText(0) == controls.FIRST
        assert controls.start_box.itemText(1) == "2024Q1"
        assert controls.end_box.itemText(0) == controls.LATEST
        assert controls.end_box.itemText(1) == "2026Q2", "the nearest quarters first"
        assert controls.start_box.count() == 11

    def test_the_picks_reach_the_queries(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = self.controls(qtbot, catalog)
        controls.tooltips.set_coverage(coverage())
        controls.refresh_tooltips()
        picked = [CloudProvider.AWS, CloudProvider.AZURE]

        controls.providers_box.tree.set_checked(picked)
        self.pick(controls.start_box, "2024Q3")
        self.pick(controls.end_box, "2025Q2")
        controls.dynamic_box.setChecked(True)

        (query_,) = controls.queries()
        assert set(query_.providers) == set(picked)
        assert (query_.start, query_.end, query_.dynamic) == ("2024Q3", "2025Q2", True)
        tooltip = controls.run_button.toolTip()
        assert "2024Q3 to 2025Q2" in tooltip
        assert "quarter by quarter" in tooltip

    def test_a_bound_moved_past_the_other_moves_it_too(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = self.controls(qtbot, catalog)
        controls.tooltips.set_coverage(coverage())
        controls.refresh_tooltips()
        self.pick(controls.end_box, "2024Q4")

        self.pick(controls.start_box, "2025Q3")
        assert controls.reach()[1:3] == ("2025Q3", "2025Q3")

        self.pick(controls.end_box, "2024Q2")
        assert controls.reach()[1:3] == ("2024Q2", "2024Q2")
        assert controls.queries(), "the frame stays valid"

    def test_a_pick_no_longer_offered_goes_back_to_the_bound(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = self.controls(qtbot, catalog)
        controls.tooltips.set_coverage(coverage())
        controls.refresh_tooltips()
        self.pick(controls.start_box, "2025Q1")
        assert controls.reach()[1] == "2025Q1"

        controls.tooltips.set_coverage([])
        controls.refresh_tooltips()

        assert controls.reach()[1] is None

    def test_no_provider_is_not_every_provider(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        controls = self.controls(qtbot, catalog)
        assert controls.run_button.isEnabled()

        controls.providers_box.tree.set_checked([])

        assert not controls.run_button.isEnabled()
        assert controls.queries() == []
        assert "at least one provider" in controls.run_button.toolTip()
        controls.providers_box.reset()
        assert controls.run_button.isEnabled()
        assert controls.queries()[0].providers == []

    def test_the_legend_shows_the_reach(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        panel.controls.set_targets([ProviderMetric.REVENUE])
        chips = panel.legend.chips
        assert chips[DriverRole.PROVIDERS].value == "all"
        assert chips[DriverRole.PERIOD].value == "first to latest"

        panel.controls.tooltips.set_coverage(coverage())
        panel.controls.refresh_tooltips()
        panel.controls.providers_box.tree.set_checked([CloudProvider.AWS])
        self.pick(panel.controls.start_box, "2025Q1")
        panel.controls.dynamic_box.setChecked(True)

        assert chips[DriverRole.PROVIDERS].value == f"1 · {Theme().provider_label(CloudProvider.AWS)}"
        assert "2025Q1 to latest" in chips[DriverRole.PERIOD].value
        assert "dynamic" in chips[DriverRole.PERIOD].toolTip()


class TestEvolutionView:
    def run(self, panel: DriversPanel, values: List[ProviderMetricValue]) -> None:
        panel.bridge.refresh = AsyncMock(return_value=0)  # type: ignore[method-assign]
        panel.home_markets.refresh = AsyncMock(return_value=0)  # type: ignore[method-assign]
        panel.controls.run_button.click()
        job, on_done, _ = panel.loop.submit.call_args.args  # type: ignore[attr-defined]
        storage = MagicMock()
        storage.refresh_metrics = AsyncMock(return_value=90)
        storage.metrics.list = AsyncMock(return_value=values)
        on_done(asyncio.run(job(storage)))

    def panel(self, qtbot: QtBot, catalog: MetricCatalog, dynamic: bool) -> DriversPanel:
        panel = DriversPanel(Theme(), MagicMock(), catalog)
        qtbot.addWidget(panel)
        panel.controls.set_targets([ProviderMetric.REVENUE])
        panel.controls.set_checked([ProviderMetric.REGIONS, ProviderMetric.CAPEX])
        panel.controls.dynamic_box.setChecked(dynamic)
        return panel

    def test_a_static_run_asks_for_the_dynamic_mode(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, False)

        self.run(panel, over_time())

        assert panel.outcome is not None
        assert panel.outcome[0].evolution == []
        assert "Tick Dynamic" in panel.evolution.message.text()
        assert panel.evolution.table.rowCount() == 0
        assert not panel.evolution.export_button.isEnabled()

    def test_a_dynamic_run_fills_the_view_and_opens_it(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, True)
        with qtbot.waitSignal(panel.evolution.view_requested) as opened:
            self.run(panel, over_time())

        assert opened.args == [DriverCard.EVOLUTION.value]
        lines = {line.key: line for line in panel.evolution.chart.values}
        assert set(lines) == {ProviderMetric.REGIONS.value, ProviderMetric.CAPEX.value}
        capex = lines[ProviderMetric.CAPEX.value]
        assert capex.dots
        assert len(capex.points) == 6
        assert capex.bounds, "the intervals are kept for the band"
        assert all(value > 0.5 for _, value in capex.points), "the planted relation at each date"
        headers = panel.evolution.table.headers()
        assert headers[0] == "Quarter"
        assert panel.evolution.table.rowCount() == 12
        assert panel.evolution.table.cells()[0][0] == "2025Q2", "the latest quarter first"
        assert "past 4" in panel.evolution.message.text()
        assert panel.evolution.export_button.isEnabled()

    def test_the_criteria_without_a_curve_are_named(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, True)
        panel.controls.set_checked([ProviderMetric.CAPEX, ProviderMetric.PRODUCTS])

        self.run(panel, over_time())

        name = catalog.label(ProviderMetric.PRODUCTS)
        assert (
            f"No curve for: {name} (never measured at the same dates as the target)" in panel.evolution.message.text()
        )

    def test_what_limits_the_curves_shows_above_them(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, True)
        late = PROVIDERS[6:]
        values = [value for value in over_time() if value.period >= "2025Q1" or value.provider not in late]

        self.run(panel, values)

        assert "⚠ The observations vary from 6 to 12" in panel.evolution.message.text()

    def test_a_criterion_keeps_its_colour_whatever_the_others_do(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, True)

        self.run(panel, over_time())

        colors = {line.key: line.color for line in panel.evolution.chart.values}
        assert colors[ProviderMetric.REGIONS.value] == Theme.DRIVER_CURVE_COLORS[0]
        assert colors[ProviderMetric.CAPEX.value] == Theme.DRIVER_CURVE_COLORS[1]

    def test_the_points_are_exported(self, qtbot: QtBot, catalog: MetricCatalog, tmp_path: Path) -> None:
        panel = self.panel(qtbot, catalog, True)
        self.run(panel, over_time())
        path = tmp_path / "curves.csv"

        assert panel.evolution.export(path) == path

        with path.open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        assert len(rows) == 12
        assert rows[0]["quarter"] == "2025Q2"
        assert {row["criterion"] for row in rows} == {ProviderMetric.REGIONS.value, ProviderMetric.CAPEX.value}

    def test_nothing_to_follow_says_why(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, True)

        self.run(panel, [])

        assert f"Nothing is stored for {catalog.label(ProviderMetric.REVENUE)} yet" in panel.evolution.message.text()
        assert panel.evolution.export(Path("never-written.csv")) is None

    def test_the_summary_states_the_reach(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, False)
        panel.controls.tooltips.set_coverage(coverage())
        panel.controls.refresh_tooltips()
        panel.controls.providers_box.tree.set_checked(PROVIDERS[:12])
        panel.controls.end_box.setCurrentIndex(panel.controls.end_box.findData("2025Q1"))

        self.run(panel, over_time())

        assert f"12 of {len(PROVIDERS)} providers picked, first to 2025Q1" in panel.summary.text()

    def test_a_frame_without_the_target_says_to_widen_it(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, False)
        panel.controls.tooltips.set_coverage(coverage())
        panel.controls.refresh_tooltips()
        panel.controls.start_box.setCurrentIndex(panel.controls.start_box.findData("2026Q1"))

        self.run(panel, over_time())

        label = catalog.label(ProviderMetric.REVENUE)
        assert (
            f"{label} is measured from 2024Q1 to 2025Q2, outside the time frame 2026Q1 to latest"
            in panel.summary.text()
        )

    def test_too_few_providers_explains_why_and_what_works(self, qtbot: QtBot, catalog: MetricCatalog) -> None:
        panel = self.panel(qtbot, catalog, True)
        values = [value for value in over_time() if value.provider in PROVIDERS[:4]]

        self.run(panel, values)

        message = panel.evolution.message.text()
        assert (
            f"{catalog.label(ProviderMetric.REVENUE)} has at most 4 observations at any date, 5 are needed" in message
        )
        assert "All 4 providers measuring" in message
        assert message == panel.evolution.chart.message

    def test_a_provider_without_the_target_is_named_with_those_measuring_it(
        self, qtbot: QtBot, catalog: MetricCatalog
    ) -> None:
        panel = self.panel(qtbot, catalog, False)
        late = PROVIDERS[20]
        panel.controls.providers_box.tree.set_checked([late])
        values = [value for value in over_time() if value.provider is PROVIDERS[0]]

        self.run(panel, values)

        theme = Theme()
        assert f"{theme.provider_label(late)} does not measure" in panel.summary.text()
        assert f"pick {theme.provider_label(PROVIDERS[0])}." in panel.summary.text()

    def test_the_analysis_view_opens_the_tab(self, qtbot: QtBot, offline_loop: StorageLoop) -> None:
        view = AnalysisView(Theme(), offline_loop, store=ChartStateStore())
        qtbot.addWidget(view)

        view.drivers.evolution.open_view()

        assert view.drivers_card.body_of(DriverCard.EVOLUTION.value) is view.drivers.evolution
        assert view.drivers_card.current_key() == DriverCard.EVOLUTION.value
        assert view.drivers_card.tools().currentWidget() is view.drivers.evolution.tools, "its tools in the header"


class TestBands:
    def chart(self, qtbot: QtBot, lines: int) -> TimeSeriesChart:
        chart = TimeSeriesChart(Theme())
        qtbot.addWidget(chart)
        chart.set_gap(140.0)
        chart.set_data(
            [
                ChartLine(
                    key=f"line-{index}",
                    label=f"Line {index}",
                    color="#4f8cff",
                    points=[(date(2024, 3, 1), 0.2), (date(2024, 6, 1), 0.3)],
                    bounds=[(date(2024, 3, 1), -0.9, 0.5), (date(2024, 6, 1), 0.0, 0.6)],
                )
                for index in range(lines)
            ],
            [],
            "",
            False,
            False,
            "test",
        )
        return chart

    def test_the_bands_show_only_when_few_lines_do(self, qtbot: QtBot) -> None:
        chart = self.chart(qtbot, TimeSeriesChart.MAX_BANDS + 1)
        assert chart._banded() == []

        chart.hidden = {"line-0"}

        assert len(chart._banded()) == TimeSeriesChart.MAX_BANDS

    def test_the_value_axis_makes_room_for_the_bands(self, qtbot: QtBot) -> None:
        chart = self.chart(qtbot, 1)

        low, high = chart._y_range(2023.0, 2025.0)

        assert low < -0.9
        assert high > 0.6

    def test_a_fixed_axis_stays_fixed_until_the_rate_of_change(self, qtbot: QtBot) -> None:
        chart = self.chart(qtbot, 1)
        chart.set_value_range((-1.0, 1.0))
        assert chart._y_range(2023.0, 2025.0) == (-1.0, 1.0)

        chart.set_derivative(True)

        assert chart._y_range(2023.0, 2025.0) != (-1.0, 1.0)
        assert all(line.bounds == [] for line in chart.lines), "a rate of change has no interval"

    def test_the_chart_paints_with_bands(self, qtbot: QtBot) -> None:
        chart = self.chart(qtbot, 2)
        chart.resize(800, 400)

        assert not chart.grab().isNull()
