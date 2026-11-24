from __future__ import annotations

# Standard Library Imports.
from typing import List, Optional, Tuple

# Third Party Imports.
from pydantic import AwareDatetime, BaseModel, Field

# First Party Imports.
from models.cloud.enums import MarketPlayer, MarketRegion
from models.stats.market_report import LEADERS, MarketReport
from models.stats.market_share import MarketShare


class MarketStatistics(BaseModel):
    """The cloud market figures published by a market research firm, as crawled at a given time.

    Attributes:
        source (str): The market research firm, e.g. `Synergy Research Group`.
        crawled_at (AwareDatetime): When the figures were crawled, timezone-aware.
        reports (List[MarketReport]): The published figures, one report per period, region and segment.
    """

    source: str = Field(min_length=1, description="The market research firm.")
    crawled_at: AwareDatetime = Field(description="When the figures were crawled, timezone-aware.")
    reports: List[MarketReport] = Field(default_factory=list, description="The published figures.")

    def _own_report(self, report: MarketReport) -> Optional[MarketReport]:
        """Remove from a report the shares another publication reported.

        Args:
            report (MarketReport): The report.

        Returns:
            Optional[MarketReport]: The report with its own figures, `None` when nothing else was published.
        """
        shares = [share for share in report.shares if share.source_url is None]
        if not shares and report.market_size_bn is None and report.growth_pct is None and not report.mentions:
            return None
        return report.model_copy(update={"shares": shares})

    def _with_quoted(self, report: MarketReport, quoted: MarketReport) -> MarketReport:
        """Add to a report the shares of the players it does not quantify.

        Args:
            report (MarketReport): The report, whose figures are never replaced.
            quoted (MarketReport): The shares another publication reports for the same quarter.

        Returns:
            MarketReport: The report and the added shares, without any taking the top-level shares over 100%.
        """
        size = report.market_size_bn if report.market_size_bn is not None else quoted.market_size_bn
        shares = list(report.shares)
        known = {share.player for share in shares}
        total = sum(share.share_pct for share in shares if share.part_of is None)
        for share in quoted.shares:
            if share.player in known:
                continue
            nested = MarketPlayer.BIG_THREE in known and share.player in LEADERS
            if not nested and total + share.share_pct > 100:
                continue
            total += 0.0 if nested else share.share_pct
            part_of = MarketPlayer.BIG_THREE if nested else None
            url = share.source_url or quoted.source_url
            shares.append(MarketShare.model_validate({**share.model_dump(), "part_of": part_of, "source_url": url}))
        return report.model_copy(update={"shares": shares, "market_size_bn": size})

    def _order(self, report: MarketReport) -> Tuple[str, str, Tuple[int, int]]:
        """Get the sort key of a report: as the crawl orders them.

        Args:
            report (MarketReport): The report.

        Returns:
            Tuple[str, str, Tuple[int, int]]: Its region, its segment and its period.
        """
        return report.region.value, report.segment.value, report.sort_key()

    def merged_with(self, *sources: MarketStatistics) -> MarketStatistics:
        """Add the shares other sources report of this firm's figures, for the players they lack.

        Args:
            *sources (MarketStatistics): The reports of the other sources, the most trusted first.

        Returns:
            MarketStatistics: These statistics, whose own figures are unchanged, with the added shares marked by their
                `source_url`, a missing market size filled, and a report for each period only the others cover.

        Notes:
            Merging again gives the same result: the shares added by an earlier merge are removed first, so that a
            corrected or a withdrawn figure of another source does not stay.
        """
        own = [kept for report in self.reports if (kept := self._own_report(report)) is not None]
        by_key = {(report.period, report.region, report.segment): report for report in own}
        for quoted in sources:
            for report in quoted.reports:
                if report.region not in (MarketRegion.WORLDWIDE, MarketRegion.EUROPE):
                    continue
                key = (report.period, report.region, report.segment)
                base = by_key.get(key)
                empty = report.model_copy(update={"shares": []})
                by_key[key] = self._with_quoted(base if base is not None else empty, report)
        return self.model_copy(update={"reports": sorted(by_key.values(), key=self._order)})

    @property
    def size(self) -> int:
        """Get the number of reports.

        Returns:
            int: The number of reports, not serialized.
        """
        return len(self.reports)
