from __future__ import annotations

# Standard Library Imports.
import csv
from logging import Logger, getLogger
from operator import itemgetter
from pathlib import Path
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

# First Party Imports.
from analytics.drivers.correlation.dynamic_correlation import DynamicCorrelation
from analytics.drivers.matrix.quarter_calendar import QuarterCalendar
from gui.analysis.cards.chart_table_view import ChartTableView
from gui.analysis.compounding.cards.report_table import ReportTable
from gui.analysis.drivers.notes.column_guide import ColumnGuide
from gui.analysis.markets.charts.time_series_chart import TimeSeriesChart
from gui.theme import Theme
from models.drivers.dynamics.correlation_point import CorrelationPoint
from models.drivers.dynamics.criterion_evolution import CriterionEvolution
from models.drivers.enums import DriverCard, DriverColumn, DriverWarningKind, ProviderMetric
from models.drivers.help.driver_help import DriverHelp
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.results.driver_result import DriverResult
from models.markets.charts.chart_line import ChartLine

type EvolutionRow = Tuple[str, ProviderMetric, CorrelationPoint]


class DriverEvolutionView(QWidget):
    """How the correlation of each criterion with the target evolves: a curve per criterion over every number.

    Attributes:
        EMPTY (ClassVar[str]): What the view says before a dynamic run.
        NOTHING (ClassVar[str]): What it says when no correlation could be followed and the run did not say why.
        ISOLATE (ClassVar[str]): How to see the intervals, added to what the curves show.
        CAVEATS (ClassVar[Tuple[DriverWarningKind, ...]]): The warnings repeated above the curves they limit.
        SIGNIFICANT (ClassVar[float]): The q-value below which a correlation is marked significant.
        STRONG (ClassVar[float]): The q-value below which it is marked strongly significant.
        GAP_DAYS (ClassVar[float]): The most days two points may be apart and still be joined: a missing quarter
            breaks a curve.
        Y_RANGE (ClassVar[Tuple[float, float]]): The value axis: a correlation runs from -1 to 1.
        COLUMNS (ClassVar[Tuple[DriverColumn, ...]]): The explained columns of the table, after the quarter.
        view_requested (pyqtSignal): Emitted with the key of this view, to show it after a dynamic run.
        theme (Theme): The application theme.
        catalog (MetricCatalog): The names of the metrics.
        help (DriverHelp): The explanation of the dynamic mode on each scope.
        guide (ColumnGuide): Explains the columns of the table.
        calendar (QuarterCalendar): Places the quarters on the time axis.
        message (QLabel): What the curves show, or why there are none.
        chart (TimeSeriesChart): A curve per criterion, its 95% interval as a band when few are shown.
        table (ReportTable): Every point of every curve.
        derivative_box (QCheckBox): Draws the rate of change of each curve.
        export_button (QPushButton): Saves every point as CSV.
        tools (QWidget): The header tools of the view.
        rows (List[EvolutionRow]): The points shown, the latest quarter first.
        logger (Logger): The view logger.

    Notes:
        The value axis stays at -1 to 1 so that a small move does not look large, and a date without enough
        observations stays a gap. The width of the bands tells the fragile dates apart.
    """

    EMPTY: ClassVar[str] = "Tick Dynamic, then Run: the correlation of each criterion is followed quarter by quarter."
    NOTHING: ClassVar[str] = (
        f"No correlation can be followed: no date has at "
        f"least {DynamicCorrelation.MIN_OBSERVATIONS} observations of "  # noqa: E501
        "both the target and a criterion for the providers and the time frame picked."
    )
    ISOLATE: ClassVar[str] = (
        "Click legend entries to hide curves: "   # noqa: E501
        "with at most {bands} shown, their 95% intervals appear."
    )
    CAVEATS: ClassVar[Tuple[DriverWarningKind, ...]] = (
        DriverWarningKind.NO_CURVE,
        DriverWarningKind.FRAGILE_DATES,
        DriverWarningKind.CHANGING_SAMPLE,
    )
    SIGNIFICANT: ClassVar[float] = 0.05
    STRONG: ClassVar[float] = 0.01
    GAP_DAYS: ClassVar[float] = 140.0
    Y_RANGE: ClassVar[Tuple[float, float]] = (-1.0, 1.0)
    COLUMNS: ClassVar[Tuple[DriverColumn, ...]] = (
        DriverColumn.CRITERION,
        DriverColumn.RHO,
        DriverColumn.RHO_Q,
        DriverColumn.PARTIAL,
        DriverColumn.OBSERVATIONS,
    )

    view_requested = pyqtSignal(str)

    def __init__(
        self,
        theme: Theme,
        catalog: MetricCatalog,
        help_: DriverHelp,
        guide: ColumnGuide,
        logger: Optional[Logger] = None,
    ) -> None:
        """Build the empty view.

        Args:
            theme (Theme): The application theme.
            catalog (MetricCatalog): The names of the metrics.
            help_ (DriverHelp): The explanation of the dynamic mode on each scope.
            guide (ColumnGuide): Explains the columns of the table.
            logger (Optional[Logger]): The view logger.
        """
        super().__init__()
        self.theme, self.catalog, self.help, self.guide = theme, catalog, help_, guide
        self.logger = logger if logger else getLogger(__name__)
        self.calendar = QuarterCalendar()
        self.rows: List[EvolutionRow] = []
        self.message = QLabel(self.EMPTY)
        self.message.setObjectName("muted")
        self.message.setWordWrap(True)
        self.chart = TimeSeriesChart(theme)
        self.chart.set_gap(self.GAP_DAYS)
        self.chart.set_value_range(self.Y_RANGE)
        self.chart.set_message(self.EMPTY)
        self.table = ReportTable(fitted=False)
        self.derivative_box = QCheckBox("Rate of change")
        self.derivative_box.setToolTip("Draw how fast each correlation changes, per year, instead of its value")
        self.export_button = QPushButton("Export CSV")
        self.export_button.setToolTip("Save every point of every curve")
        self.export_button.setEnabled(False)
        self.tools = QWidget()
        tools = QHBoxLayout(self.tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.addWidget(self.derivative_box)
        tools.addWidget(self.export_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self.message)
        layout.addWidget(ChartTableView(self.chart, self.table), 1)
        self.derivative_box.toggled.connect(self.chart.set_derivative)
        self.export_button.clicked.connect(self._on_export)
        self.logger.debug("Evolution of the correlations ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _clear(self, message: str) -> None:
        """Empty the view, saying why.

        Args:
            message (str): What the view says.
        """
        self.logger.debug("Evolution view emptied: %s", message)
        self.rows = []
        self.message.setText(message)
        self.chart.set_message(message)
        self.table.fill([], [], [])
        self.export_button.setEnabled(False)

    def _line(self, curve: CriterionEvolution, color: str) -> ChartLine:
        """Build the line of a criterion.

        Args:
            curve (CriterionEvolution): Its correlations by quarter.
            color (str): Its colour.

        Returns:
            ChartLine: A dot per quarter, the intervals known as bounds.
        """
        points = [(self.calendar.day(point.period), point.rho) for point in curve.points]
        bounds = [
            (self.calendar.day(point.period), point.low, point.high)
            for point in curve.points
            if point.low is not None and point.high is not None
        ]
        self.logger.debug("Curve of %s: %d points, %d intervals.", curve.criterion.value, len(points), len(bounds))
        return ChartLine(
            key=curve.criterion.value,
            label=self.catalog.label(curve.criterion),
            color=color,
            dots=True,
            points=points,
            bounds=bounds,
        )

    def _stars(self, q_value: float) -> str:
        """Mark the significance of a correlation.

        Args:
            q_value (float): Its q-value.

        Returns:
            str: `**`, `*` or nothing.
        """
        return "**" if q_value < self.STRONG else "*" if q_value < self.SIGNIFICANT else ""

    def _cells(self, row: EvolutionRow) -> List[str]:
        """Write a row of the table.

        Args:
            row (EvolutionRow): The quarter, the criterion and the correlation.

        Returns:
            List[str]: The cells.
        """
        period, criterion, point = row
        interval = f"{point.low:+.2f} to {point.high:+.2f}" if point.low is not None and point.high is not None else "-"
        return [
            period,
            self.catalog.label(criterion),
            f"{point.rho:+.2f}{self._stars(point.q_value)}",
            interval,
            f"{point.q_value:.3g}",
            f"{point.partial:+.2f}" if point.partial is not None else "-",
            str(point.observations),
        ]

    def _color(self, point: CorrelationPoint) -> Optional[str]:
        """Colour the correlation of a row: by its sign when it is significant.

        Args:
            point (CorrelationPoint): The correlation.

        Returns:
            Optional[str]: The colour, `None` for the default one.
        """
        if point.q_value >= self.SIGNIFICANT:
            return None
        return self.theme.DRIVER_POSITIVE if point.rho >= 0 else self.theme.DRIVER_NEGATIVE

    def _fill_table(self) -> None:
        """Write every point in the table, the latest quarter first."""
        headers = [
            "Quarter",
            self.guide.title(DriverColumn.CRITERION),
            self.guide.title(DriverColumn.RHO),
            "95% interval",
            self.guide.title(DriverColumn.RHO_Q),
            self.guide.title(DriverColumn.PARTIAL),
            self.guide.title(DriverColumn.OBSERVATIONS),
        ]
        tooltips = [
            "The quarter of the correlation",
            self.guide.tooltip(DriverColumn.CRITERION),
            self.guide.tooltip(DriverColumn.RHO),
            "Where the correlation of that quarter probably lies (bootstrap by provider)",
            self.guide.tooltip(DriverColumn.RHO_Q),
            self.guide.tooltip(DriverColumn.PARTIAL),
            self.guide.tooltip(DriverColumn.OBSERVATIONS),
        ]
        colors: List[List[Optional[str]]] = [
            [None, None, self._color(row[2]), None, None, None, None] for row in self.rows
        ]
        self.table.fill(headers, tooltips, [self._cells(row) for row in self.rows], colors)
        for position in range(self.table.rowCount()):
            item = self.table.item(position, 1)
            if item is not None:
                item.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.logger.debug("Evolution table filled: %d points.", len(self.rows))

    def _describe(self, result: DriverResult) -> str:
        """Say what the curves show.

        Args:
            result (DriverResult): The analysis.

        Returns:
            str: What a date compares and how to see the intervals, then the criteria without a curve and what limits
                the reading of the curves, a line each.
        """
        query = result.query
        explained = self.help.choice(f"dynamic-{query.scope.value}")
        if explained is None:
            self.logger.warning("The dynamic mode on the %s scope is not explained.", query.scope.value)
        isolate = self.ISOLATE.format(bands=self.chart.MAX_BANDS)
        caveats = [f"⚠ {warning.message}" for warning in result.warnings if warning.kind in self.CAVEATS]
        self.logger.debug("Curves described: %d caveats.", len(caveats))
        return "\n".join([f"{explained.summary if explained else ''} {isolate}".strip(), *caveats])

    def _write_csv(self, path: Path) -> None:
        """Write every point as CSV.

        Args:
            path (Path): The file.
        """
        self.logger.debug("Writing %d points to %s.", len(self.rows), path)
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["quarter", "criterion", "rho", "low", "high", "q_value", "partial", "observations"])
            for period, criterion, point in self.rows:
                writer.writerow(
                    [
                        period,
                        criterion.value,
                        f"{point.rho:.6g}",
                        f"{point.low:.6g}" if point.low is not None else "",
                        f"{point.high:.6g}" if point.high is not None else "",
                        f"{point.q_value:.6g}",
                        f"{point.partial:.6g}" if point.partial is not None else "",
                        point.observations,
                    ]
                )
        self.logger.info("%d points of the correlations exported to %s.", len(self.rows), path)

    def _save(self, path: Optional[Path]) -> Optional[Path]:
        """Save every point as CSV.

        Args:
            path (Optional[Path]): The file, asked for when `None`.

        Returns:
            Optional[Path]: The file written, `None` when there is nothing to save, the dialog is cancelled or the file
                cannot be written.
        """
        if not self.rows:
            self.logger.warning("No point of the correlations to export yet.")
            return None
        if path is None:
            name, _ = QFileDialog.getSaveFileName(self, "Export the correlations", "correlations.csv", "CSV (*.csv)")
            if not name:
                self.logger.warning("Export of the correlations cancelled.")
                return None
            path = Path(name)
        try:
            self._write_csv(path)
        except OSError as e:
            self.logger.error("The correlations cannot be exported to %s: %s", path, e.strerror)
            self.message.setText(f"The correlations cannot be exported to {path}: {e.strerror}")
            return None
        return path

    def _on_export(self) -> None:
        """Ask where to save every point, then save it."""
        self.logger.debug("Export of the correlations asked for.")
        self._save(None)

    ############################
    # Publicly Exposed Methods #
    ############################

    def show_result(self, result: DriverResult) -> None:
        """Show the curves of a result.

        Args:
            result (DriverResult): The analysis, its evolution empty unless it ran in the dynamic mode.
        """
        query = result.query
        if not query.dynamic:
            self.logger.debug("Analysis of %s not dynamic: no curve.", query.target.value)
            self._clear(self.EMPTY)
            return
        if not result.evolution:
            self.logger.warning("No correlation of %s can be followed.", query.target.value)
            self._clear(
                next(
                    (warning.message for warning in result.warnings if warning.kind is DriverWarningKind.NO_CURVE),
                    self.NOTHING,
                )
            )
            return
        colors = self.theme.DRIVER_CURVE_COLORS
        lines = [
            self._line(curve, colors[query.criteria.index(curve.criterion) % len(colors)]) for curve in result.evolution
        ]
        criteria = ",".join(criterion.value for criterion in query.criteria)
        providers = ",".join(provider.value for provider in query.providers)
        reach = f"{criteria}/{providers}/{query.start}/{query.end}"
        key = f"drivers/evolution/{query.target}/{query.scope}/{query.lag}/{reach}"
        self.chart.set_data(lines, [], "", False, False, key)
        rows = [(point.period, curve.criterion, point) for curve in result.evolution for point in curve.points]
        self.rows = sorted(rows, key=itemgetter(0), reverse=True)
        self._fill_table()
        self.message.setText(self._describe(result))
        self.export_button.setEnabled(True)
        self.logger.info("Evolution of %s shown: %d curves, %d points.", query.target.value, len(lines), len(rows))

    def open_view(self) -> None:
        """Ask the card to show this view."""
        self.logger.debug("Evolution view asked for.")
        self.view_requested.emit(DriverCard.EVOLUTION.value)

    def export(self, path: Optional[Path] = None) -> Optional[Path]:
        """Save every point as CSV.

        Args:
            path (Optional[Path]): The file, asked for when `None`.

        Returns:
            Optional[Path]: The file written, `None` when there is nothing to save, the dialog is cancelled or the file
                cannot be written.
        """
        return self._save(path)
