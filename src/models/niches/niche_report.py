from __future__ import annotations

# Standard Library Imports.
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.niches.niche_query import NicheQuery
from models.niches.results.niche_coverage import NicheCoverage
from models.niches.results.niche_market_year import NicheMarketYear
from models.niches.results.pair_overlap import PairOverlap
from models.niches.results.provider_breadth import ProviderBreadth


class NicheReport(BaseModel):
    """Everything a niche-dynamics analysis gives, shown card by card and in the generated document.

    Attributes:
        query (NicheQuery): What was computed.
        domains (int): The number of domains, the resources of the use profiles.
        coverage (List[NicheCoverage]): How much of each live catalogue is dated.
        breadths (List[ProviderBreadth]): The breadth of each provider and year.
        overlaps (List[PairOverlap]): The overlap of every ordered pair of providers and year.
        market (List[NicheMarketYear]): The summary of the overlaps of each year.
    """

    model_config = ConfigDict(frozen=True)

    query: NicheQuery = Field(description="What was computed.")
    domains: int = Field(default=0, ge=0, description="The number of domains.")
    coverage: List[NicheCoverage] = Field(default_factory=list, description="The dated share of each catalogue.")
    breadths: List[ProviderBreadth] = Field(default_factory=list, description="The breadths.")
    overlaps: List[PairOverlap] = Field(default_factory=list, description="The overlaps.")
    market: List[NicheMarketYear] = Field(default_factory=list, description="The yearly summaries.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def years(self) -> List[int]:
        """List the years computed.

        Returns:
            List[int]: The years with at least two providers compared, in order.
        """
        return sorted({row.year for row in self.market})

    def breadth(self, provider: CloudProvider, year: int) -> Optional[ProviderBreadth]:
        """Get a provider's breadth in a year.

        Args:
            provider (CloudProvider): The provider.
            year (int): The year.

        Returns:
            Optional[ProviderBreadth]: Its breadth, `None` when it was not compared that year.
        """
        return next((row for row in self.breadths if row.provider is provider and row.year == year), None)

    def overlap(self, provider: CloudProvider, rival: CloudProvider, year: int) -> Optional[PairOverlap]:
        """Get the overlap of a pair in a year.

        Args:
            provider (CloudProvider): The provider under pressure.
            rival (CloudProvider): The provider pressing on it.
            year (int): The year.

        Returns:
            Optional[PairOverlap]: The overlap, `None` when either was not compared that year.
        """
        return next(
            (row for row in self.overlaps if row.provider is provider and row.rival is rival and row.year == year),
            None,
        )
