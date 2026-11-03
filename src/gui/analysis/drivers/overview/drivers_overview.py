from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from gui.analysis.cards.overview_board import OverviewContent, OverviewFinding, OverviewTile
from models.drivers.enums import DriverCard, DriverFinding
from models.drivers.help.driver_help import DriverHelp
from models.drivers.metrics.metric_catalog import MetricCatalog
from models.drivers.results.driver_result import DriverResult
from models.overview.enums import FindingTone


class DriversOverview:
    """Write the overview of a rise-drivers run: its headline figures and its findings in plain sentences.

    Attributes:
        SIGNIFICANT (ClassVar[float]): The q-value (correlations) and p-value (Granger) below which a result counts.
        NAMED (ClassVar[int]): The most criteria named in a sentence (the others counted).
        help (DriverHelp): The captions and the sentence templates (`overview` group of the help).
        catalog (MetricCatalog): The names of the criteria.
        logger (Logger): The writer logger.

    Notes:
        - Every figure of a sentence is read from the result, never estimated: a finding whose data is missing is left
          out.
        - Each finding links to the view showing its numbers.
    """

    SIGNIFICANT: ClassVar[float] = 0.05
    NAMED: ClassVar[int] = 4

    def __init__(self, driver_help: DriverHelp, catalog: MetricCatalog, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            driver_help (DriverHelp): The captions and the sentence templates.
            catalog (MetricCatalog): The names of the criteria.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.help = driver_help
        self.catalog = catalog

    ############################
    # Internal Helpers Methods #
    ############################

    def _sentence(self, finding: DriverFinding, values: Dict[str, str]) -> str:
        """Fill the template of a finding.

        Args:
            finding (DriverFinding): The finding.
            values (Dict[str, str]): The value of each placeholder.

        Returns:
            str: The sentence, empty when its template names an unknown placeholder.
        """
        try:
            return self.help.text("overview", finding.value).format_map(values)
        except (KeyError, ValueError) as e:
            self.logger.error("The overview template %s cannot be filled: %s", finding.value, e)
            return ""

    def _tile(self, finding: DriverFinding, value: str) -> OverviewTile:
        """Build a headline figure.

        Args:
            finding (DriverFinding): The figure.
            value (str): Its value.

        Returns:
            OverviewTile: The value, its caption and its explanation.
        """
        return value, self.help.title("overview", finding.value), self.help.text("overview", finding.value)

    def _names(self, names: List[str]) -> str:
        """Name some criteria in a sentence.

        Args:
            names (List[str]): The names, the most important first.

        Returns:
            str: The first `NAMED` names, then how many more.
        """
        shown = ", ".join(names[: self.NAMED])
        return f"{shown} and {len(names) - self.NAMED} more" if len(names) > self.NAMED else shown

    def _predominant(self, result: DriverResult, target: str) -> Optional[OverviewFinding]:
        """Find the criterion carrying the most of the explained variance.

        Args:
            result (DriverResult): The analysis.
            target (str): The name of the target.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a regression.
        """
        if not result.coefficients or not result.r2:
            return None
        leader = max(result.coefficients, key=lambda coefficient: coefficient.importance)
        text = self._sentence(
            DriverFinding.PREDOMINANT,
            {
                "criterion": self.catalog.label(leader.criterion),
                "target": target,
                "share": f"{100 * leader.importance / result.r2:.0f} %",
                "r2": f"{result.r2:.2f}",
            },
        )
        return text, DriverCard.IMPORTANCE.value, FindingTone.POSITIVE

    def _fit(self, result: DriverResult, target: str) -> Optional[OverviewFinding]:
        """Say how well the regression holds out of sample.

        Args:
            result (DriverResult): The analysis.
            target (str): The name of the target.

        Returns:
            Optional[OverviewFinding]: The finding (a warning when the leave-one-out fit is under half the fit),
                `None` without a regression.
        """
        if result.r2 is None:
            return None
        loo = result.loo_r2
        text = self._sentence(
            DriverFinding.FIT,
            {"r2": f"{result.r2:.2f}", "target": target, "loo": f"{loo:.2f}" if loo is not None else "not computed"},
        )
        holds = loo is not None and loo >= result.r2 / 2
        return text, DriverCard.RESULTS.value, FindingTone.NEUTRAL if holds else FindingTone.WARNING

    def _correlated(self, result: DriverResult, target: str) -> Optional[OverviewFinding]:
        """Find the criteria significantly correlated with the target.

        Args:
            result (DriverResult): The analysis.
            target (str): The name of the target.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a correlation.
        """
        if not result.correlations:
            return None
        found = sorted(
            (cell for cell in result.correlations if cell.q_value < self.SIGNIFICANT), key=lambda cell: -abs(cell.rho)
        )
        names = [f"{self.catalog.label(cell.criterion)} (rho {cell.rho:+.2f})" for cell in found]
        text = self._sentence(
            DriverFinding.CORRELATED,
            {
                "count": str(len(found)),
                "total": str(len(result.correlations)),
                "target": target,
                "names": self._names(names) or "none",
            },
        )
        return text, DriverCard.CORRELATIONS.value, FindingTone.POSITIVE if found else FindingTone.WARNING

    def _coefficients(self, result: DriverResult) -> Optional[OverviewFinding]:
        """Find the criteria whose coefficient interval excludes zero.

        Args:
            result (DriverResult): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a regression.
        """
        if not result.coefficients:
            return None
        found = [
            coefficient
            for coefficient in result.coefficients
            if coefficient.low is not None
            and coefficient.high is not None
            and (coefficient.low > 0 or coefficient.high < 0)
        ]
        names = [f"{self.catalog.label(item.criterion)} (beta {item.beta:+.2f})" for item in found]
        text = self._sentence(
            DriverFinding.COEFFICIENTS,
            {"count": str(len(found)), "total": str(len(result.coefficients)), "names": self._names(names) or "none"},
        )
        return text, DriverCard.COEFFICIENTS.value, FindingTone.POSITIVE if found else FindingTone.WARNING

    def _leads(self, result: DriverResult, target: str) -> Optional[OverviewFinding]:
        """Find the criteria which lead the target.

        Args:
            result (DriverResult): The analysis.
            target (str): The name of the target.

        Returns:
            Optional[OverviewFinding]: The finding, `None` when no criterion leads it.
        """
        found = [
            self.catalog.label(cell.criterion)
            for cell in result.correlations
            if cell.granger_p is not None and cell.granger_p < self.SIGNIFICANT
        ]
        if not found:
            return None
        text = self._sentence(DriverFinding.LEADS, {"names": self._names(found), "target": target})
        return text, DriverCard.RESULTS.value, FindingTone.POSITIVE

    def _caveats(self, result: DriverResult) -> Optional[OverviewFinding]:
        """Count the warnings limiting the conclusions.

        Args:
            result (DriverResult): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding (the warnings are listed under the findings), `None` without
                warning.
        """
        if not result.warnings:
            return None
        text = self._sentence(DriverFinding.CAVEATS, {"count": str(len(result.warnings))})
        return text, "", FindingTone.WARNING

    ############################
    # Publicly Exposed Methods #
    ############################

    def content(self, result: DriverResult) -> OverviewContent:
        """Write the overview of a run.

        Args:
            result (DriverResult): The analysis.

        Returns:
            OverviewContent: The headline figures and the findings (those whose data is there).
        """
        target = self.catalog.label(result.query.target)
        tiles = [
            self._tile(DriverFinding.OBSERVATIONS, str(result.observations)),
            self._tile(DriverFinding.PROVIDERS, str(result.providers)),
            self._tile(DriverFinding.R2, f"{result.r2:.2f}" if result.r2 is not None else "-"),
            self._tile(DriverFinding.LOO_R2, f"{result.loo_r2:.2f}" if result.loo_r2 is not None else "-"),
        ]
        found = [
            self._predominant(result, target),
            self._fit(result, target),
            self._correlated(result, target),
            self._coefficients(result),
            self._leads(result, target),
            self._caveats(result),
        ]
        findings = [finding for finding in found if finding is not None and finding[0]]
        if not findings:
            self.logger.warning("No rise-drivers finding for %s.", result.query.target.value)
        self.logger.info("Rise-drivers overview written: %d findings.", len(findings))
        return tiles, findings
