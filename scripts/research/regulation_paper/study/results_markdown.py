from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence

# First Party Imports.
from scripts.research.regulation_paper.models.enums import Verdict
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.verdict_count import VerdictCount


class ResultsMarkdown:
    """Write the results of a validation: the headline, the scorecard and every claim, as Markdown.

    Attributes:
        TESTED (ClassVar[List[Verdict]]): The verdicts of a claim the data could test, best first.
        logger (Logger): The writer logger.
    """

    TESTED: ClassVar[List[Verdict]] = [
        Verdict.SUPPORTED,
        Verdict.PARTLY_SUPPORTED,
        Verdict.NOT_CONFIRMED,
        Verdict.CONTRADICTED,
    ]

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the writer.

        Args:
            logger (Optional[Logger]): The writer logger.
        """
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _cell(self, text: str) -> str:
        """Make a text fit a table cell.

        Args:
            text (str): The text.

        Returns:
            str: The text, its pipes escaped and its lines joined.
        """
        self.logger.debug("Make a text fit a table cell (text=%s).", text)
        return text.replace("|", "\\|").replace("\n", " ")

    def _claim(self, position: int, result: ClaimResult) -> List[str]:
        """Write the section of a claim.

        Args:
            position (int): Its number.
            result (ClaimResult): Its result.

        Returns:
            List[str]: The lines of its section.
        """
        self.logger.debug("Write the section of a claim (position=%s).", position)
        lines = [f"### {position}. {result.title} — {result.verdict.label}", "", f"**Finding.** {result.finding}", ""]
        lines += [f"- **Paper** ({result.paper_source}): {result.paper_value}", f"- **Data**: {result.observed}"]
        if result.method:
            lines.append(f"- **Method**: {result.method}")
        lines += [f"- **Caveat**: {caveat}" for caveat in result.caveats]
        lines += [f"- **Data used**: {source}" for source in result.sources]
        if result.missing:
            lines.append(f"- **Missing**: {result.missing}")
        lines += [f"  - {where}" for where in result.where]
        return [*lines, ""]

    ############################
    # Publicly Exposed Methods #
    ############################

    def counts(self, results: Sequence[ClaimResult]) -> List[VerdictCount]:
        """Count the claims of each verdict.

        Args:
            results (Sequence[ClaimResult]): The results.

        Returns:
            List[VerdictCount]: The claims of each verdict that has some, best first.
        """
        self.logger.info("Count the claims of each verdict (results=%d).", len(results))
        order = [*self.TESTED, Verdict.NOT_TESTABLE, Verdict.PENDING]
        counts = [
            VerdictCount(verdict=verdict, count=sum(1 for result in results if result.verdict == verdict))
            for verdict in order
        ]
        return [count for count in counts if count.count]

    def headline(self, results: Sequence[ClaimResult]) -> str:
        """Sum the validation up in a sentence.

        Args:
            results (Sequence[ClaimResult]): The results.

        Returns:
            str: How many claims the data could test and what it says of them.
        """
        self.logger.info("Sum the validation up in a sentence (results=%d).", len(results))
        counts = {count.verdict: count.count for count in self.counts(results)}
        tested = sum(counts.get(verdict, 0) for verdict in self.TESTED)
        parts = [f"{counts[verdict]} {verdict.label.lower()}" for verdict in self.TESTED if verdict in counts]
        said = ", ".join(parts) if parts else "none yet"
        return f"{tested} of {len(results)} claims testable with the project's data: {said}."

    def render(self, paper: PaperSpec, results: Sequence[ClaimResult], day: date) -> str:
        """Write the results.

        Args:
            paper (PaperSpec): The paper.
            results (Sequence[ClaimResult]): The result of each claim, in the paper's order.
            day (date): The day of the run.

        Returns:
            str: The Markdown document.
        """
        self.logger.info("Write the results (results=%d, day=%s).", len(results), day)
        lines = [
            f'# Validation of "{paper.title}"',
            "",
            f"{paper.authors}, *{paper.journal}*, {paper.year}. DOI "
            f"[{paper.doi}](https://doi.org/{paper.doi}). Funded by {paper.funding}.",
            "",
            f"Run on {day:%d %B %Y} against the project's database by `uv run validate-regulation-paper`.",
            "",
            f"**{self.headline(results)}**",
            "",
            "| # | Claim | Paper | Project data | Verdict |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {position} | {self._cell(result.title)} | {self._cell(result.paper_value)} | "
            f"{self._cell(result.observed)} | **{result.verdict.label}** |"
            for position, result in enumerate(results, start=1)
        ]
        lines += ["", "## Claims", ""]
        for position, result in enumerate(results, start=1):
            lines += self._claim(position, result)
        return "\n".join(lines)
