from __future__ import annotations

# Standard Library Imports.
from dataclasses import replace
from logging import Logger, getLogger
from typing import ClassVar, Dict, Iterable, Iterator, List, Optional, Tuple

# Third Party Imports.
import numpy

# First Party Imports.
from analytics.drivers.correlation.correlation_analysis import CorrelationAnalysis
from analytics.drivers.diagnosis.reach_diagnosis import ReachDiagnosis
from analytics.drivers.matrix.driver_matrix import DriverMatrix
from analytics.drivers.matrix.driver_panel import DriverPanel
from models.drivers.dynamics.correlation_point import CorrelationPoint
from models.drivers.dynamics.criterion_evolution import CriterionEvolution
from models.drivers.enums import DriverScope, DriverWarningKind, ProviderMetric
from models.drivers.metrics.provider_metric_value import ProviderMetricValue
from models.drivers.query.driver_query import DriverQuery
from models.drivers.results.driver_warning import DriverWarning


class DynamicCorrelation:
    """Follow the correlation of each criterion with the target over a time frame (the dynamic mode).

    Attributes:
        AS_OF_QUARTERS (ClassVar[int]): How many quarters a value counts for on the latest-quarter scope, the date
            included.
        WINDOW_QUARTERS (ClassVar[int]): The quarters of yearly changes behind each date on the panel scope.
        BOOTSTRAP (ClassVar[int]): The most bootstrap resamples per criterion and date (one analysis runs per date).
        MIN_OBSERVATIONS (ClassVar[int]): The fewest observations a correlation is computed from.
        FEW (ClassVar[int]): The observations below which a date is called fragile.
        CHANGE_RATIO (ClassVar[int]): How many times the observations of a criterion may vary along the curve before
            the sample is called changing.
        SCOPE_NAMES (ClassVar[Dict[DriverScope, str]]): The name of each scope, as its picker writes it.
        panel (DriverPanel): Builds the observations of each date.
        correlations (CorrelationAnalysis): Correlates each date.
        reach (ReachDiagnosis): Says why the providers and the time frame leave the target without a value.
        logger (Logger): The analysis logger.

    Notes:
        - On the latest-quarter scope a date compares the providers with each other, each taking its latest value of
          the past quarters. On the panel scope a date pools the yearly changes of the trailing quarters.
        - Each date runs the static correlation analysis: the same intervals, q-values and partial correlations.
        - A date where a criterion has too few observations, or is constant, has no point for it: a gap in its line,
          never a made-up value. The curve is also read with its warnings: few observations make it noisy, and a
          sample growing along it can move it without any change in the relationship.
        - The fewest observations is 5, the first size where a rank correlation can be significant at all: at 4 even a
          perfect agreement has an exact two-sided p of 8%, and small samples only take a few values, so they would
          draw plateaus at -1, 0 and 1 that read as findings.
        - A criterion without a curve is reported with its cause and its figures (`no-curve`). A remedy is only
          suggested once it was tried: the settings it names do give a curve.
    """

    AS_OF_QUARTERS: ClassVar[int] = 4
    WINDOW_QUARTERS: ClassVar[int] = 8
    BOOTSTRAP: ClassVar[int] = 200
    MIN_OBSERVATIONS: ClassVar[int] = 5
    FEW: ClassVar[int] = 8
    CHANGE_RATIO: ClassVar[int] = 2
    SCOPE_NAMES: ClassVar[Dict[DriverScope, str]] = {
        DriverScope.CROSS_SECTION: "Latest quarter",
        DriverScope.PANEL: "Every quarter (panel)",
    }

    def __init__(
        self,
        panel: DriverPanel,
        correlations: CorrelationAnalysis,
        reach: Optional[ReachDiagnosis] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the analysis.

        Args:
            panel (DriverPanel): Builds the observations of each date.
            correlations (CorrelationAnalysis): Correlates each date.
            reach (Optional[ReachDiagnosis]): Says why the providers and the frame leave the target without a value.
            logger (Optional[Logger]): The analysis logger.
        """
        self.panel = panel
        self.correlations = correlations
        self.logger = logger if logger else getLogger(__name__)
        self.reach = reach if reach else ReachDiagnosis(panel)
        self.logger.debug("Dynamic correlation ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _dates(self, query: DriverQuery, periods: Iterable[str]) -> List[str]:
        """List the dates of a curve: every quarter from the first to the last one of the target in the time frame.

        Args:
            query (DriverQuery): The analysis.
            periods (Iterable[str]): The quarters holding the target.

        Returns:
            List[str]: The quarters, oldest first, none when the target is not measured in the frame.
        """
        inside = [period for period in periods if self.panel.inside(period, query)]
        if not inside:
            self.logger.warning("%s is not measured in the time frame: no curve.", query.target)
            return []
        calendar = self.panel.calendar
        first, last = calendar.index(min(inside, key=calendar.index)), calendar.index(max(inside, key=calendar.index))
        self.logger.debug("Curve of %s over %d quarters.", query.target, last - first + 1)
        return [calendar.period(index) for index in range(first, last + 1)]

    def _correlatable(self, matrix: DriverMatrix) -> DriverMatrix:
        """Keep the criteria a date can correlate: enough observations with the target, neither of them constant.

        Args:
            matrix (DriverMatrix): The observations of the date.

        Returns:
            DriverMatrix: The observations of these criteria only.
        """
        columns = []
        held = numpy.isfinite(matrix.y)
        for column in range(len(matrix.criteria)):
            rows = held & numpy.isfinite(matrix.x[:, column])
            if (
                int(rows.sum()) >= self.MIN_OBSERVATIONS
                and numpy.ptp(matrix.x[rows, column]) > 0
                and numpy.ptp(matrix.y[rows]) > 0
            ):
                columns.append(column)
        return replace(matrix, criteria=[matrix.criteria[column] for column in columns], x=matrix.x[:, columns])

    def _dated_matrices(
        self, query: DriverQuery, values: List[ProviderMetricValue]
    ) -> Iterator[Tuple[str, DriverMatrix]]:
        """Build the observations of each date of a curve.

        Args:
            query (DriverQuery): The analysis.
            values (List[ProviderMetricValue]): The measures.

        Yields:
            Tuple[str, DriverMatrix]: Each quarter of the curve and its observations.
        """
        match query.scope:
            case DriverScope.PANEL:
                self.logger.info("Correlations of %s followed on trailing yearly changes.", query.target)
                whole = self.panel.panel(query.model_copy(update={"start": None, "end": None}), values)
                for date in self._dates(query, whole.periods):
                    yield date, self.panel.window(whole, date, self.WINDOW_QUARTERS)
            case _:
                self.logger.info("Correlations of %s followed between the providers.", query.target)
                metrics = [query.target, *query.criteria, *query.controls]
                levels = self.panel.levels(values, metrics, query.providers)
                held = {period for by_metric in levels.values() for period in by_metric.get(query.target, {})}
                for date in self._dates(query, held):
                    yield date, self.panel.as_of(query, levels, date, self.AS_OF_QUARTERS)

    def _tally(self, matrix: DriverMatrix, most: Dict[ProviderMetric, int]) -> int:
        """Count the observations of a date, keeping the most each criterion reached with the target.

        Args:
            matrix (DriverMatrix): The observations of the date.
            most (Dict[ProviderMetric, int]): The most observations of each criterion so far, updated.

        Returns:
            int: The observations of the target at that date.
        """
        held = numpy.isfinite(matrix.y)
        for column, criterion in enumerate(matrix.criteria):
            most[criterion] = max(most.get(criterion, 0), int((held & numpy.isfinite(matrix.x[:, column])).sum()))
        return int(held.sum())

    def _best(self, query: DriverQuery, values: List[ProviderMetricValue]) -> int:
        """Try a setting: how many observations does its best date give a correlation?

        Args:
            query (DriverQuery): The setting.
            values (List[ProviderMetricValue]): The measures.

        Returns:
            int: The most observations of a correlation it can compute, 0 when it gives no curve.
        """
        best = 0
        for _, matrix in self._dated_matrices(query, values):
            usable = self._correlatable(matrix)
            held = numpy.isfinite(usable.y)
            for column in range(len(usable.criteria)):
                best = max(best, int((held & numpy.isfinite(usable.x[:, column])).sum()))
        self.logger.debug("A setting of %s reaches %d observations.", query.target, best)
        return best

    def _remedies(self, query: DriverQuery, values: List[ProviderMetricValue]) -> List[str]:
        """Say which change of the picks gives a curve, each one tried.

        Args:
            query (DriverQuery): The analysis without a curve.
            values (List[ProviderMetricValue]): The measures.

        Returns:
            List[str]: A sentence per thing to change or known not to help, the most direct first.
        """
        label = self.panel.catalog.label(query.target)
        measuring = len({value.provider for value in values if value.metric is query.target})
        remedies: List[str] = []
        if query.providers:
            everyone = self._best(query.model_copy(update={"providers": []}), values)
            remedies.append(
                f"Picking more providers reaches {everyone} observations."
                if everyone >= self.MIN_OBSERVATIONS
                else f"Picking more providers would not help: {measuring} measure {label}."
            )
        else:
            remedies.append(f"All {measuring} providers measuring {label} are already read.")
        if query.start is not None or query.end is not None:
            framed = self._best(query.model_copy(update={"start": None, "end": None}), values)
            if framed >= self.MIN_OBSERVATIONS:
                remedies.append(f"Widening the time frame reaches {framed} observations.")
        other = DriverScope.PANEL if query.scope is DriverScope.CROSS_SECTION else DriverScope.CROSS_SECTION
        lag = max(query.lag, 1) if other is DriverScope.PANEL else 0
        scoped = self._best(query.model_copy(update={"scope": other, "lag": lag}), values)
        if scoped >= self.MIN_OBSERVATIONS:
            remedies.append(f"{self.SCOPE_NAMES[other]} reaches {scoped} observations: try it.")
        else:
            remedies.append("Add values to conf/metrics/manual-metrics.yaml, or pick a target more providers measure.")
        self.logger.info("%d remedies found for the curves of %s.", len(remedies), query.target)
        return remedies

    def _cause(self, criterion: ProviderMetric, most: Dict[ProviderMetric, int]) -> str:
        """Say why a criterion has no curve.

        Args:
            criterion (ProviderMetric): The criterion.
            most (Dict[ProviderMetric, int]): The most observations each criterion reached with the target at a date.

        Returns:
            str: Its name and its cause, e.g. `Analyst mentions (at most 3 observations at a date, 5 are needed)`.
        """
        name = self.panel.catalog.label(criterion)
        count = most.get(criterion, 0)
        if count == 0:
            return f"{name} (never measured at the same dates as the target)"
        if count < self.MIN_OBSERVATIONS:
            return f"{name} (at most {count} observations at a date, {self.MIN_OBSERVATIONS} are needed)"
        return f"{name} (constant wherever it has {self.MIN_OBSERVATIONS} observations or more)"

    def _no_curve(
        self,
        query: DriverQuery,
        values: List[ProviderMetricValue],
        points: Dict[ProviderMetric, List[CorrelationPoint]],
        most: Dict[ProviderMetric, int],
        target_most: int,
    ) -> List[DriverWarning]:
        """Say which criteria have no curve, why, and what would give one.

        Args:
            query (DriverQuery): The analysis.
            values (List[ProviderMetricValue]): The measures.
            points (Dict[ProviderMetric, List[CorrelationPoint]]): The points of each criterion.
            most (Dict[ProviderMetric, int]): The most observations each criterion reached with the target at a date.
            target_most (int): The most observations of the target at a date.

        Returns:
            List[DriverWarning]: The `no-curve` warning, none when every criterion has its curve.
        """
        left = [criterion for criterion, found in points.items() if not found]
        if not left:
            self.logger.debug("Every criterion of %s has its curve.", query.target)
            return []
        label = self.panel.catalog.label(query.target)
        causes = ", ".join(self._cause(criterion, most) for criterion in left)
        if len(left) < len(points):
            self.logger.warning("%d of the %d criteria have no curve.", len(left), len(points))
            message = f"No curve for: {causes}."
            return [DriverWarning(kind=DriverWarningKind.NO_CURVE, message=message, subjects=left)]
        self.logger.warning("No criterion of %s has a curve.", query.target)
        gap = self.reach.target_gap(query, values)
        if gap is not None:
            return [DriverWarning(kind=DriverWarningKind.NO_CURVE, message=gap, subjects=left)]
        if target_most == 0:
            head = (
                f"{label} has no yearly change for the providers and the time frame picked: a panel needs two values "
                "of a provider a year apart."
            )
        elif target_most < self.MIN_OBSERVATIONS:
            head = f"{label} has at most {target_most} observations at any date, {self.MIN_OBSERVATIONS} are needed."
        else:
            head = f"{label} reaches {target_most} observations at a date, but no criterion can follow it: {causes}."
        message = " ".join([head, *self._remedies(query, values)])
        return [DriverWarning(kind=DriverWarningKind.NO_CURVE, message=message, subjects=left)]

    def _warnings(self, points: Dict[ProviderMetric, List[CorrelationPoint]]) -> List[DriverWarning]:
        """Say what limits the reading of the curves.

        Args:
            points (Dict[ProviderMetric, List[CorrelationPoint]]): The points of each criterion.

        Returns:
            List[DriverWarning]: The fragile dates and the changing samples, none when the curves are sound.
        """
        warnings: List[DriverWarning] = []
        counts = [point.observations for found in points.values() for point in found]
        if not counts:
            return warnings
        fragile = sum(1 for count in counts if count < self.FEW)
        if 2 * fragile > len(counts):
            warnings.append(
                DriverWarning(
                    kind=DriverWarningKind.FRAGILE_DATES,
                    message=f"{fragile} of the {len(counts)} points "
                    f"rest on fewer than {self.FEW} observations: "
                    "read the width of the intervals before any move of the curves.",
                )
            )
        changing = [
            criterion
            for criterion, found in points.items()
            if found
            and max(point.observations for point in found)
            >= self.CHANGE_RATIO * min(point.observations for point in found)
        ]
        if changing:
            lowest, highest = min(counts), max(counts)
            warnings.append(
                DriverWarning(
                    kind=DriverWarningKind.CHANGING_SAMPLE,
                    message=f"The observations vary from {lowest} to {highest} "
                    "along the curves: a move can come from "
                    "who is included, not from a change in the relationship.",
                    subjects=changing,
                )
            )
        if warnings:
            self.logger.warning(
                "%d caveats on the curves: %d of %d points fragile.", len(warnings), fragile, len(counts)
            )
        return warnings

    ############################
    # Publicly Exposed Methods #
    ############################

    def evolution(
        self, query: DriverQuery, values: List[ProviderMetricValue]
    ) -> Tuple[List[CriterionEvolution], List[DriverWarning]]:
        """Compute the correlation of each criterion with the target at each quarter of the time frame.

        Args:
            query (DriverQuery): The analysis.
            values (List[ProviderMetricValue]): The measures.

        Returns:
            Tuple[List[CriterionEvolution], List[DriverWarning]]: The curve of each criterion holding at least one
                point, in the order of the criteria, and what limits their reading.
        """
        self.logger.debug("Following the correlations of %s (%s).", query.target, query.scope)
        points: Dict[ProviderMetric, List[CorrelationPoint]] = {criterion: [] for criterion in query.criteria}
        most: Dict[ProviderMetric, int] = {}
        target_most = 0
        dates = 0
        bootstrap = min(query.bootstrap, self.BOOTSTRAP)
        for date, matrix in self._dated_matrices(query, values):
            dates += 1
            target_most = max(target_most, self._tally(matrix, most))
            usable = self._correlatable(matrix)
            if not usable.criteria:
                continue
            cells, _ = self.correlations.analyse(usable, bootstrap, query.seed)
            for cell in cells:
                points[cell.criterion].append(
                    CorrelationPoint(
                        period=date,
                        rho=cell.rho,
                        low=cell.low,
                        high=cell.high,
                        q_value=cell.q_value,
                        partial=cell.partial,
                        observations=cell.observations,
                    )
                )
        evolution = [
            CriterionEvolution(criterion=criterion, points=found) for criterion, found in points.items() if found
        ]
        if not evolution:
            self.logger.warning("No correlation of %s can be followed in the time frame.", query.target)
        self.logger.info(
            "Correlations of %s followed: %d criteria over %d quarters.", query.target, len(evolution), dates
        )
        return evolution, self._no_curve(query, values, points, most, target_most) + self._warnings(points)
