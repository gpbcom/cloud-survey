from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger
from typing import ClassVar, Dict, List, Optional

# First Party Imports.
from scripts.research.regulation_paper.checks.claim import ClaimCheck
from scripts.research.regulation_paper.checks.quarter_clock import QuarterClock
from scripts.research.regulation_paper.db.database import Database
from scripts.research.regulation_paper.models.enums import PolicyEvent, ProviderMetric, Verdict
from scripts.research.regulation_paper.models.paper.claim_spec import ClaimSpec
from scripts.research.regulation_paper.models.paper.spec import PaperSpec
from scripts.research.regulation_paper.models.providers.provider_directory import ProviderDirectory
from scripts.research.regulation_paper.models.result.claim_result import ClaimResult
from scripts.research.regulation_paper.models.result.evidence_series import EvidenceSeries


class InnovationCheck(ClaimCheck):
    """Test whether the providers launch products every year, and compare the launches around the Data Act.

    Every provider with dated launches is counted.

    Attributes:
        DRAWN (ClassVar[int]): The most active providers drawn one by one, the others summed in one line.
        clock (QuarterClock): Counts in quarters.
    """

    DRAWN: ClassVar[int] = 6

    def __init__(
        self, database: Database, paper: PaperSpec, providers: ProviderDirectory, logger: Optional[Logger] = None
    ) -> None:
        """Initialize the check.

        Args:
            database (Database): The open database.
            paper (PaperSpec): The paper, its claims and its dated events.
            providers (ProviderDirectory): The display name and colour of each provider.
            logger (Optional[Logger]): The check logger.
        """
        super().__init__(database, paper, providers, logger)
        self.clock = QuarterClock(self.logger)

    ############################
    # Internal Helpers Methods #
    ############################

    def _around(self, launches: Dict[str, Dict[int, float]], pivot: int, done: int) -> Optional[str]:
        """Compare the launches of the four quarters after an event with the four before it.

        Args:
            launches (Dict[str, Dict[int, float]]): The launches by provider and numbered quarter.
            pivot (int): The quarter of the event (counted before it).
            done (int): The first quarter not completed yet.

        Returns:
            Optional[str]: The comparison, `None` when four quarters have not passed since the event.
        """
        self.logger.debug(
            "Compare the launches of the four quarters after an event with the four before it (launches=%d, "
            "pivot=%s, done=%s).",
            len(launches),
            pivot,
            done,
        )
        if pivot + 4 >= done:
            return None
        before = sum(q.get(index, 0.0) for q in launches.values() for index in range(pivot - 3, pivot + 1))
        after = sum(q.get(index, 0.0) for q in launches.values() for index in range(pivot + 1, pivot + 5))
        if before <= 0:
            return None
        change = (after / before - 1) * 100
        return (
            f"{after:.0f} launches in the four quarters after the Data Act applied, against {before:.0f} in the "
            f"four before ({change:+.0f}%)."
        )

    def _series(self, yearly: Dict[str, List[float]], years: List[int]) -> List[EvidenceSeries]:
        """Draw the launches of the most active providers, the others summed in one line.

        Args:
            yearly (Dict[str, List[float]]): The launches of each provider, per year.
            years (List[int]): The years.

        Returns:
            List[EvidenceSeries]: One line per leading provider, then one for all the others.
        """
        self.logger.debug(
            "Draw the launches of the most active providers, the others summed in one line (yearly=%d, years=%d).",
            len(yearly),
            len(years),
        )
        ranked = sorted(yearly, key=lambda provider: -sum(yearly[provider]))
        lines = [
            EvidenceSeries(
                label=self._name(provider),
                provider=provider,
                points=[(date(year, 7, 1), count) for year, count in zip(years, yearly[provider], strict=True)],
            )
            for provider in ranked[: self.DRAWN]
        ]
        others = ranked[self.DRAWN :]
        if others:
            summed = [sum(yearly[provider][position] for provider in others) for position in range(len(years))]
            lines.append(
                EvidenceSeries(
                    label=f"{len(others)} other providers",
                    points=[(date(year, 7, 1), count) for year, count in zip(years, summed, strict=True)],
                    dashed=True,
                )
            )
        return lines

    async def _launches(self, done: int) -> Dict[str, Dict[int, float]]:
        """Read the dated launches of every provider, per completed quarter.

        Args:
            done (int): The first quarter not completed yet (left out).

        Returns:
            Dict[str, Dict[int, float]]: The launches by provider and numbered quarter.

        Raises:
            DatabaseError: If the measures cannot be read.
        """
        self.logger.debug("Read the dated launches of every provider, per completed quarter (done=%s).", done)
        launches: Dict[str, Dict[int, float]] = {}
        for value in await self.market.metrics(ProviderMetric.LAUNCHES):
            index = self.clock.index(value.period)
            if index is not None and index < done:
                launches.setdefault(value.provider, {})[index] = value.value
        return launches

    ############################
    # Publicly Exposed Methods #
    ############################

    async def run(self, claim: ClaimSpec) -> ClaimResult:
        """Test the claim: supported when enough provider-years have launches.

        Each provider is counted from its first dated launch.

        Args:
            claim (ClaimSpec): The claim, with its `start_year` and the `share` of provider-years required.

        Returns:
            ClaimResult: What the dated launches say of it.

        Raises:
            DatabaseError: If the measures cannot be read.
            KeyError: If `claims.yaml` misses a parameter.
        """
        self.logger.info("Test the claim: supported when enough provider-years have launches.")
        first_year, share = int(claim.parameter("start_year")), claim.parameter("share")
        done = self.clock.of(date.today())
        launches = await self._launches(done)
        method = (
            "Products each provider launched per year, dated from its catalogue pages; a provider's years are "
            "counted from its first dated launch."
        )
        last_year = done // 4 - 1
        years = list(range(first_year, last_year + 1))
        yearly: Dict[str, List[float]] = {
            provider: [sum(quarters.get(year * 4 + k, 0.0) for k in range(4)) for year in years]
            for provider, quarters in launches.items()
        }
        counted = {
            provider: [count for count in counts[next((i for i, c in enumerate(counts) if c > 0), len(counts)) :]]
            for provider, counts in yearly.items()
        }
        total = sum(len(counts) for counts in counted.values())
        if not total or not years:
            return self._result(claim, Verdict.NOT_TESTABLE, "No dated launch since the start year.", "", method)
        active = sum(1 for counts in counted.values() for count in counts if count > 0)
        ratio = active / total
        verdict = Verdict.SUPPORTED if ratio >= share else Verdict.PARTLY_SUPPORTED
        per_year = sum(sum(counts) for counts in yearly.values()) / len(years)
        idle = sorted(
            (self._name(provider) for provider, counts in counted.items() if counts and min(counts) == 0),
        )
        finding = (
            f"The {len(counted)} providers with dated launches launched products in {active} of {total} "
            f"provider-years ({first_year}-{last_year}), {per_year:.0f} launches a year together."
        )
        if idle:
            finding += f" A year without launch: {', '.join(idle)}."
        data_act = self.paper.event(PolicyEvent.DATA_ACT_APPLIES)
        around = self._around(launches, self.clock.of(data_act.day), done) if data_act else None
        if around:
            finding += f" {around}"
        return self._result(
            claim,
            verdict,
            f"Launches in {active} of {total} provider-years; {per_year:.0f} a year",
            finding,
            method,
            caveats=[
                "A launch is dated when the catalogue or an archived page gives a date: undated products are left out.",
                "Counts measure how often providers launch, not how new the products are.",
                "The Data Act comparison is confounded by the AI boom; its interoperability rules apply in steps.",
            ],
            sources=["Dated product launches of the crawled catalogues (provider_metrics, launches)"],
            chart_title="Products launched per year",
            unit="launches",
            series=self._series(yearly, years),
            events=self._events(PolicyEvent.DATA_ACT_APPLIES),
        )
