from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Sequence, Tuple

# First Party Imports.
from gui.analysis.cards.overview_board import OverviewContent, OverviewFinding, OverviewTile
from gui.analysis.compounding.cards.card_format import CardFormat
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.enums import EcosystemCard, EcosystemFinding, Precedence
from models.ecosystems.help.ecosystem_help import EcosystemHelp
from models.overview.enums import FindingTone


class EcosystemsOverview:
    """Write the overview of an ecosystem-cooperation run: its headline figures and its findings in plain sentences.

    Attributes:
        help (EcosystemHelp): The captions and the sentence templates (`overview` group of the help).
        format (CardFormat): The writer of the provider names.
        compared (Sequence[Precedence]): The precedences where both entries are dated and comparable.
        logger (Logger): The writer logger.

    Notes:
        - Every figure of a sentence is read from the report
          never estimated: a finding whose data is missing is left out.
        - Each finding links to the view showing its numbers (the key of its card).
    """

    def __init__(
        self,
        ecosystem_help: EcosystemHelp,
        card_format: CardFormat,
        compared: Sequence[Precedence],
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the writer.

        Args:
            ecosystem_help (EcosystemHelp): The captions and the sentence templates.
            card_format (CardFormat): The writer of the provider names.
            compared (Sequence[Precedence]): The precedences where both entries are dated and comparable.
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.help = ecosystem_help
        self.format = card_format
        self.compared = list(compared)

    ############################
    # Internal Helpers Methods #
    ############################

    def _sentence(self, finding: EcosystemFinding, values: Dict[str, str]) -> str:
        """Fill the template of a finding.

        Args:
            finding (EcosystemFinding): The finding.
            values (Dict[str, str]): The value of each placeholder.

        Returns:
            str: The sentence, empty when its template names an unknown placeholder.
        """
        try:
            return self.help.text("overview", finding.value).format_map(values)
        except (KeyError, ValueError) as e:
            self.logger.error("The overview template %s cannot be filled: %s", finding.value, e)
            return ""

    def _tile(self, finding: EcosystemFinding, value: str) -> OverviewTile:
        """Build a headline figure.

        Args:
            finding (EcosystemFinding): The figure.
            value (str): Its value.

        Returns:
            OverviewTile: The value, its caption and its explanation.
        """
        return value, self.help.title("overview", finding.value), self.help.text("overview", finding.value)

    def _multihomed(self, report: EcosystemReport) -> Optional[float]:
        """Get the share of the publishers listed on two marketplaces or more.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            Optional[float]: The share, `None` without publishers.
        """
        if not report.publishers:
            return None
        return sum(row.publishers for row in report.degrees if row.marketplaces > 1) / report.publishers

    def _reach(self, report: EcosystemReport) -> Optional[OverviewFinding]:
        """Find the marketplaces whose publishers list elsewhere the most and the least.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` with fewer than two marketplaces.
        """
        measured = [row for row in report.reach if row.publishers]
        if len(measured) < 2:
            return None
        most = max(measured, key=lambda row: row.multihomed / row.publishers)
        least = min(measured, key=lambda row: row.multihomed / row.publishers)
        text = self._sentence(
            EcosystemFinding.REACH,
            {
                "most": self.format.provider(most.provider),
                "most_share": f"{100 * most.multihomed / most.publishers:.0f} %",
                "least": self.format.provider(least.provider),
                "least_share": f"{100 * least.multihomed / least.publishers:.0f} %",
            },
        )
        return text, EcosystemCard.CONTROLS.value, FindingTone.NEUTRAL

    def _shared(self, report: EcosystemReport, config: EcosystemConfig) -> Optional[OverviewFinding]:
        """Find the pair of focus marketplaces sharing the most publishers today.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its focus marketplaces).

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a measured pair.
        """
        focus = set(config.focus)
        found = [
            row
            for row in report.shares
            if row.year is None and row.provider in focus and row.rival in focus and row.provider is not row.rival
        ]
        found = [row for row in found if row.publishers]
        if not found:
            return None
        row = max(found, key=lambda item: item.shared / item.publishers)
        text = self._sentence(
            EcosystemFinding.SHARED,
            {
                "share": f"{100 * row.shared / row.publishers:.0f} %",
                "provider": self.format.provider(row.provider),
                "rival": self.format.provider(row.rival),
            },
        )
        return text, EcosystemCard.SHARED.value, FindingTone.NEUTRAL

    def _degree(self, report: EcosystemReport) -> Optional[OverviewFinding]:
        """Find how the publishers spread over the marketplaces.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without publishers.
        """
        multi = self._multihomed(report)
        if multi is None:
            return None
        text = self._sentence(
            EcosystemFinding.DEGREE, {"single": f"{100 * (1 - multi):.0f} %", "multi": f"{100 * multi:.0f} %"}
        )
        return text, EcosystemCard.DEGREE.value, FindingTone.NEUTRAL

    def _series(self, report: EcosystemReport, config: EcosystemConfig) -> Optional[OverviewFinding]:
        """Find the configured pair whose shared share moved the most over the years.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its pairs).

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a pair measured over two years.
        """
        moves: List[Tuple[str, Tuple[int, float], Tuple[int, float]]] = []
        for pair in config.pairs:
            points = [
                (year, found.shared / found.publishers)
                for year in report.years()
                if (found := report.share(pair.provider, pair.rival, year)) is not None and found.publishers
            ]
            if len(points) > 1:
                label = f"{self.format.provider(pair.provider)} → {self.format.provider(pair.rival)}"
                moves.append((label, points[0], points[-1]))
        if not moves:
            return None
        label, first, last = max(moves, key=lambda move: abs(move[2][1] - move[1][1]))
        text = self._sentence(
            EcosystemFinding.SERIES,
            {
                "pair": label,
                "first": f"{100 * first[1]:.0f} %",
                "start": str(first[0]),
                "last": f"{100 * last[1]:.0f} %",
                "end": str(last[0]),
            },
        )
        return text, EcosystemCard.SERIES.value, FindingTone.NEUTRAL

    def _precedence(self, report: EcosystemReport, config: EcosystemConfig) -> Optional[OverviewFinding]:
        """Find the platform whose partners entered its categories first the most often.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis (its platforms).

        Returns:
            Optional[OverviewFinding]: The finding, `None` without a compared category.
        """
        rates: List[Tuple[str, int, int]] = []
        for provider in config.platforms:
            counts = report.precedence_counts(provider)
            compared = sum(counts[kind] for kind in self.compared)
            if compared:
                rates.append((self.format.provider(provider), counts[Precedence.PARTNERS_FIRST], compared))
        if not rates:
            return None
        platform, partners, compared = max(rates, key=lambda rate: rate[1] / rate[2])
        text = self._sentence(
            EcosystemFinding.PRECEDENCE,
            {
                "share": f"{100 * partners / compared:.0f} %",
                "platform": platform,
                "partners": str(partners),
                "compared": str(compared),
            },
        )
        return text, EcosystemCard.PRECEDENCE.value, FindingTone.NEUTRAL

    def _encroachment(self, report: EcosystemReport) -> Optional[OverviewFinding]:
        """Find the platform launching the most into its partners' categories in the latest year.

        Args:
            report (EcosystemReport): The analysis.

        Returns:
            Optional[OverviewFinding]: The finding, `None` without launches.
        """
        if not report.encroachment:
            return None
        year = max(row.year for row in report.encroachment)
        row = max((item for item in report.encroachment if item.year == year), key=lambda item: item.share)
        text = self._sentence(
            EcosystemFinding.ENCROACHMENT,
            {
                "year": str(year),
                "share": f"{100 * row.share:.0f} %",
                "platform": self.format.provider(row.provider),
                "held": f"{100 * row.held:.0f} %",
            },
        )
        return text, EcosystemCard.ENCROACHMENT.value, FindingTone.NEUTRAL

    ############################
    # Publicly Exposed Methods #
    ############################

    def content(self, report: EcosystemReport, config: EcosystemConfig) -> OverviewContent:
        """Write the overview of a run.

        Args:
            report (EcosystemReport): The analysis.
            config (EcosystemConfig): The scope of the analysis.

        Returns:
            OverviewContent: The headline figures and the findings (those whose data is there).
        """
        multi = self._multihomed(report)
        tiles = [
            self._tile(EcosystemFinding.MARKETPLACES, str(len(report.reach))),
            self._tile(EcosystemFinding.PUBLISHERS, str(report.publishers)),
            self._tile(EcosystemFinding.MULTIHOMED, f"{100 * multi:.0f} %" if multi is not None else "-"),
        ]
        found = [
            self._shared(report, config),
            self._reach(report),
            self._degree(report),
            self._series(report, config),
            self._precedence(report, config),
            self._encroachment(report),
        ]
        findings = [finding for finding in found if finding is not None and finding[0]]
        if len(findings) < len(found):
            self.logger.warning(
                "%d of %d ecosystem findings left out (no data).", len(found) - len(findings), len(found)
            )
        self.logger.info("Ecosystem overview written: %d findings.", len(findings))
        return tiles, findings
