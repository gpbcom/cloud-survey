from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence

# First Party Imports.
from models.pricing.credibility.credibility_check import CredibilityCheck
from models.pricing.enums import CredibilityVerdict

type CheckSummary = Dict[str, float]


class CredibilityDoc:
    """Write the generated blocks of `docs/analysis/simulator-credibility.md`: the summary and every check.

    Attributes:
        SUMMARY (ClassVar[str]): The name of the summary block.
        CHECKS (ClassVar[str]): The name of the block of the checks.
        PROVIDERS (ClassVar[str]): The name of the block of the checks per provider.
        MARKS (ClassVar[Dict[CredibilityVerdict, str]]): The mark of each verdict in the tables.
        logger (Logger): The writer logger.

    Notes:
        The blocks are spliced between their markers by `PricingDocRenderer.splice` (`render-credibility-doc`).
    """

    SUMMARY: ClassVar[str] = "credibility-summary"
    CHECKS: ClassVar[str] = "credibility-checks"
    PROVIDERS: ClassVar[str] = "credibility-providers"
    MARKS: ClassVar[Dict[CredibilityVerdict, str]] = {
        CredibilityVerdict.AGREES: "✅ agrees",
        CredibilityVerdict.NEAR: "🟡 near",
        CredibilityVerdict.DIVERGES: "❌ diverges",
        CredibilityVerdict.NOT_SIMULATED: "⬜ not simulated",
    }

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _money(self, value: Optional[float]) -> str:
        """Print an amount.

        Args:
            value (Optional[float]): The amount, in US dollars.

        Returns:
            str: E.g. `1,234.56`, `-` when missing.
        """
        return "-" if value is None else f"{value:,.2f}"

    def _share(self, value: Optional[float]) -> str:
        """Print a deviation.

        Args:
            value (Optional[float]): The deviation (0.12 is 12 %).

        Returns:
            str: E.g. `+12.0 %`, `-` when missing.
        """
        return "-" if value is None else f"{value:+.1%}".replace("%", " %")

    ############################
    # Publicly Exposed Methods #
    ############################

    def summary(self, summary: CheckSummary, day: date) -> str:
        """Print the summary of the checks.

        Args:
            summary (CheckSummary): The counts and shares (`SimulatorCredibility.summary`).
            day (date): The day of the checks.

        Returns:
            str: The block.
        """
        checks, simulated = int(summary["checks"]), int(summary["simulated"])
        self.logger.debug("Credibility summary printed: %d checks.", checks)
        return "\n".join(
            [
                f"*Checked on {day.isoformat()}.*",
                "",
                "| Measure | Value |",
                "|---|---|",
                f"| Reference costs checked (use case × provider × region) | {checks} |",
                f"| Simulated by the explorer | {simulated} ({simulated / (checks or 1):.0%}) |",
                f"| Within 10 % of the reference | {summary['agrees']:.0%} of those simulated |",
                f"| Within 25 % (10 to 25 %) | {summary['near']:.0%} of those simulated |",
                f"| Median absolute deviation | {summary['median_abs_deviation']:.1%} |",
            ]
        )

    def providers(self, checks: Sequence[CredibilityCheck]) -> str:
        """Print the checks per provider and region.

        Args:
            checks (Sequence[CredibilityCheck]): The checks.

        Returns:
            str: The block: a table, a row per provider and region.
        """
        groups: Dict[str, List[CredibilityCheck]] = {}
        for check in checks:
            groups.setdefault(f"{check.provider.value} | {check.region}", []).append(check)
        rows = [
            "| Provider | Region | Checked | Simulated | Agrees | Near | Diverges | Median deviation |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for key, group in sorted(groups.items()):
            simulated = sorted(check.deviation for check in group if check.deviation is not None)
            median = simulated[len(simulated) // 2] if simulated else None
            counts = {verdict: sum(1 for check in group if check.verdict == verdict) for verdict in CredibilityVerdict}
            rows.append(
                f"| {key} | {len(group)} | {len(simulated)} | {counts[CredibilityVerdict.AGREES]} | "
                f"{counts[CredibilityVerdict.NEAR]} | {counts[CredibilityVerdict.DIVERGES]} | {self._share(median)} |"
            )
        self.logger.debug("Credibility per provider printed: %d rows.", len(groups))
        return "\n".join(rows)

    def checks(self, checks: Sequence[CredibilityCheck]) -> str:
        """Print every check.

        Args:
            checks (Sequence[CredibilityCheck]): The checks.

        Returns:
            str: The block: a table, a row per use case, provider and region.
        """
        rows = [
            "| Use case | Provider | Region | Reference ($/month) | Simulated ($/month) | Deviation | Verdict | "
            "Comparability | Note |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for check in sorted(checks, key=lambda found: (found.profile, found.provider.value, found.region)):
            note = check.note.replace("|", "/")
            rows.append(
                f"| {check.profile} | {check.provider.value} | {check.region} | {self._money(check.reference_usd)} | "
                f"{self._money(check.simulated_usd)} | {self._share(check.deviation)} | {self.MARKS[check.verdict]} | "
                f"{check.comparability.value} | {note} |"
            )
        self.logger.debug("Credibility checks printed: %d rows.", len(checks))
        return "\n".join(rows)
