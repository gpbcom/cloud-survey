from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.enums import Precedence
from models.ecosystems.results.category_precedence import CategoryPrecedence
from models.ecosystems.results.encroachment_year import EncroachmentYear
from models.ecosystems.results.marketplace_reach import MarketplaceReach
from models.ecosystems.results.multihoming_degree import MultihomingDegree
from models.ecosystems.results.publisher_share import PublisherShare


class EcosystemReport(BaseModel):
    """Everything an ecosystem-cooperation analysis gives, shown card by card and in the generated document.

    Attributes:
        query (EcosystemQuery): What was computed.
        publishers (int): The distinct publishers of every marketplace.
        reach (List[MarketplaceReach]): Each marketplace today.
        shares (List[PublisherShare]): The publishers shared by every ordered pair of marketplaces today (`year` is
            `None`), then by the configured pairs at the end of each year.
        degrees (List[MultihomingDegree]): How many publishers list on one, two or more marketplaces.
        precedences (List[CategoryPrecedence]): Who entered each category first on each platform.
        encroachment (List[EncroachmentYear]): Each platform's launches into its partners' categories, by year.
    """

    model_config = ConfigDict(frozen=True)

    query: EcosystemQuery = Field(description="What was computed.")
    publishers: int = Field(default=0, ge=0, description="The distinct publishers of every marketplace.")
    reach: List[MarketplaceReach] = Field(default_factory=list, description="Each marketplace today.")
    shares: List[PublisherShare] = Field(default_factory=list, description="The shared publishers.")
    degrees: List[MultihomingDegree] = Field(default_factory=list, description="The multihoming degrees.")
    precedences: List[CategoryPrecedence] = Field(default_factory=list, description="The category precedences.")
    encroachment: List[EncroachmentYear] = Field(default_factory=list, description="The yearly encroachment.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def years(self) -> List[int]:
        """List the years of the yearly measures.

        Returns:
            List[int]: The years with a shared-publisher series or an encroachment row, in order.
        """
        years = {row.year for row in self.shares if row.year is not None}
        years.update(row.year for row in self.encroachment)
        return sorted(years)

    def share(
        self, provider: CloudProvider, rival: CloudProvider, year: Optional[int] = None
    ) -> Optional[PublisherShare]:
        """Get the publishers two marketplaces share.

        Args:
            provider (CloudProvider): The marketplace whose publishers are counted.
            rival (CloudProvider): The marketplace they may also list on.
            year (Optional[int]): The year, `None` for today.

        Returns:
            Optional[PublisherShare]: The shared publishers, `None` when not measured.
        """
        return next(
            (row for row in self.shares if row.provider is provider and row.rival is rival and row.year == year),
            None,
        )

    def precedence_counts(self, provider: CloudProvider) -> Dict[Precedence, int]:
        """Count a platform's categories by who entered them first.

        Args:
            provider (CloudProvider): The platform.

        Returns:
            Dict[Precedence, int]: The number of categories of each precedence, every precedence present.
        """
        counts = dict.fromkeys(Precedence, 0)
        for row in self.precedences:
            if row.provider is provider:
                counts[row.precedence] += 1
        return counts

    def encroachment_of(self, provider: CloudProvider, year: int) -> Optional[EncroachmentYear]:
        """Get a platform's launches of a year into its partners' categories.

        Args:
            provider (CloudProvider): The platform.
            year (int): The year.

        Returns:
            Optional[EncroachmentYear]: The launches, `None` when not measured that year.
        """
        return next((row for row in self.encroachment if row.provider is provider and row.year == year), None)
