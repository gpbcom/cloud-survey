from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional

# First Party Imports.
from gui.analysis.cards.overview_board import OverviewContent, OverviewFinding, OverviewTile
from gui.analysis.compounding.cards.card_format import CardFormat
from gui.analysis.compounding.overview.compounding_charts import CompoundingCharts
from models.compounding.compounding_report import CompoundingReport
from models.compounding.enums import CompoundingCard, CompoundingFinding, Verdict
from models.compounding.help.compounding_help import CompoundingHelp
from models.compounding.results.scores.summary_row import SummaryRow
from models.overview.enums import FindingTone


class CompoundingOverview:
    """Write the overview of a service-compounding run: its headline figures and a finding per provider.

    Attributes:
        help (CompoundingHelp): The captions, the sentence templates and the names of the verdicts and columns.
        format (CardFormat): The writer of the provider names and estimates.
        charts (CompoundingCharts): Reads the estimates of the summary rows.
        logger (Logger): The writer logger.

    Notes:
        - Each provider (and the pooled fit) gets its verdict and its significant estimates, read from the summary,
          never estimated: a provider without a summary row is left out.
        - Each finding links to the summary, where every model's figure is.
    """

    def __init__(
        self, compounding_help: CompoundingHelp, card_format: CardFormat, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the writer.

        Args:
            compounding_help (CompoundingHelp): The captions, the templates and the names of the verdicts.
            card_format (CardFormat): The writer of the provider names and estimates.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.help = compounding_help
        self.format = card_format
        self.charts = CompoundingCharts(compounding_help, card_format)

    ############################
    # Internal Helpers Methods #
    ############################

    def _sentence(self, finding: CompoundingFinding, values: Dict[str, str]) -> str:
        """Fill the template of a finding.

        Args:
            finding (CompoundingFinding): The finding.
            values (Dict[str, str]): The value of each placeholder.

        Returns:
            str: The sentence, empty when its template names an unknown placeholder.
        """
        try:
            return self.help.text("overview", finding.value).format_map(values)
        except (KeyError, ValueError) as e:
            self.logger.error("The overview template %s cannot be filled: %s", finding.value, e)
            return ""

    def _tile(self, finding: CompoundingFinding, value: str) -> OverviewTile:
        """Build a headline figure.

        Args:
            finding (CompoundingFinding): The figure.
            value (str): Its value.

        Returns:
            OverviewTile: The value, its caption and its explanation.
        """
        return value, self.help.title("overview", finding.value), self.help.text("overview", finding.value)

    def _tone(self, verdict: Verdict) -> FindingTone:
        """Get how a verdict reads.

        Args:
            verdict (Verdict): The verdict.

        Returns:
            FindingTone: Positive when the models support the compounding, a warning when they do not or cannot tell.
        """
        match verdict:
            case Verdict.SUPPORTS:
                return FindingTone.POSITIVE
            case Verdict.MIXED:
                return FindingTone.NEUTRAL
            case _:
                return FindingTone.WARNING

    def _verdict(self, row: SummaryRow) -> OverviewFinding:
        """Say what the models say about a provider.

        Args:
            row (SummaryRow): Its summary.

        Returns:
            OverviewFinding: Its verdict and its significant estimates.
        """
        significant: List[str] = []
        for column in self.charts.ESTIMATES:
            found = self.charts.estimate(row, column)
            if found is not None and found.significant():
                significant.append(f"{self.help.title('columns', column.value)} {found.value:+.2g}")
        estimates = f"Significant: {', '.join(significant)}." if significant else "No estimate is significant."
        name = self.format.provider(row.provider) + (" (excluded)" if row.excluded else "")
        text = self._sentence(
            CompoundingFinding.VERDICT,
            {"provider": name, "verdict": self.help.title("verdicts", row.verdict.value), "estimates": estimates},
        )
        return text, CompoundingCard.SUMMARY.value, self._tone(row.verdict)

    ############################
    # Publicly Exposed Methods #
    ############################

    def content(self, report: CompoundingReport) -> OverviewContent:
        """Write the overview of a run.

        Args:
            report (CompoundingReport): The analysis.

        Returns:
            OverviewContent: The headline figures, a finding per provider and the caveats.
        """
        tiles = [
            self._tile(CompoundingFinding.PROVIDERS, str(len(report.coverage))),
            self._tile(CompoundingFinding.EVENTS, str(sum(row.events for row in report.coverage))),
            self._tile(CompoundingFinding.HAZARDS, str(sum(1 for fit in report.hazard if fit.converged))),
            self._tile(CompoundingFinding.PLACEBO, str(len(report.placebo))),
        ]
        findings = [self._verdict(row) for row in report.summary]
        if report.warnings:
            caveats = self._sentence(CompoundingFinding.CAVEATS, {"count": str(len(report.warnings))})
            findings.append((caveats, CompoundingCard.CONTROLS.value, FindingTone.WARNING))
        findings = [finding for finding in findings if finding[0]]
        if not report.summary:
            self.logger.warning("No summary row: the compounding overview has no verdict.")
        self.logger.info("Compounding overview written: %d findings.", len(findings))
        return tiles, findings
