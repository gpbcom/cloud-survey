from __future__ import annotations

# Standard Library Imports.
from collections import Counter
from logging import Logger, getLogger
from typing import Dict, List, Optional, Set

# First Party Imports.
from analytics.ecosystems.measures.publisher_names import PublisherNames
from models.cloud.enums import CloudProvider
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.ecosystems.results.marketplace_reach import MarketplaceReach
from models.ecosystems.results.multihoming_degree import MultihomingDegree
from models.ecosystems.results.publisher_share import PublisherShare

type Publishers = Dict[CloudProvider, Set[str]]


class Multihoming:
    """Measure how many publishers list on several marketplaces: the partners rival clouds share.

    Attributes:
        config (EcosystemConfig): The scope of the analysis.
        names (PublisherNames): The comparer of the publisher names.
        logger (Logger): The measure logger.

    Notes:
        - Today's measures use every live listing, dated or not.
        - The yearly measures use the dated listings only: a publisher is on a marketplace at the end of a year when
          one of its listings there is dated that year or before and was not delisted by then. Marketplaces publish
          the date of the listings still live, so a year's set is a lower bound (survivors only), and a pair is
          measured only once both marketplaces have enough dated publishers.
        - The share of the row's publishers also listed on the column's marketplace is asymmetric, like the niche
          overlap alpha: a small marketplace shares most of its publishers with a large one, not the reverse.
    """

    def __init__(self, config: EcosystemConfig, names: PublisherNames, logger: Optional[Logger] = None) -> None:
        """Initialize the measure.

        Args:
            config (EcosystemConfig): The scope of the analysis.
            names (PublisherNames): The comparer of the publisher names.
            logger (Optional[Logger]): The measure logger.
        """
        self.config = config
        self.names = names
        self.logger = logger if logger else getLogger(__name__)

    ############################
    # Internal Helpers Methods #
    ############################

    def _share(
        self, provider: CloudProvider, rival: CloudProvider, sets: Publishers, year: Optional[int]
    ) -> PublisherShare:
        """Measure the publishers two marketplaces share.

        Args:
            provider (CloudProvider): The marketplace whose publishers are counted.
            rival (CloudProvider): The marketplace they may also list on.
            sets (Publishers): The publishers of each marketplace.
            year (Optional[int]): The year measured, `None` for today.

        Returns:
            PublisherShare: The shared publishers.
        """
        mine, theirs = sets.get(provider, set()), sets.get(rival, set())
        shared = len(mine & theirs)
        union = len(mine | theirs)
        return PublisherShare(
            provider=provider,
            rival=rival,
            year=year,
            publishers=len(mine),
            shared=shared,
            share=shared / len(mine) if mine else 0.0,
            jaccard=shared / union if union else 0.0,
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    def live(self, listings: List[MarketplaceListing]) -> Publishers:
        """Get the publishers of each marketplace today.

        Args:
            listings (List[MarketplaceListing]): The listings.

        Returns:
            Publishers: The compared names of the publishers of the live listings of each marketplace.
        """
        sets: Publishers = {}
        for listing in listings:
            name = self.names.normalize(listing.publisher)
            if listing.deleted is None and name:
                sets.setdefault(listing.provider, set()).add(name)
        if not sets:
            self.logger.warning("No live listing with a publisher among %d listings.", len(listings))
        self.logger.debug("Publishers of %d marketplaces read.", len(sets))
        return sets

    def dated(self, listings: List[MarketplaceListing], year: int) -> Publishers:
        """Get the publishers of each marketplace at the end of a year, from the dated listings.

        Args:
            listings (List[MarketplaceListing]): The listings.
            year (int): The year.

        Returns:
            Publishers: The publishers with a listing dated that year or before and not delisted by then.
        """
        sets: Publishers = {}
        for listing in listings:
            if listing.year is None or listing.year > year:
                continue
            if listing.deleted is not None and listing.deleted <= year:
                continue
            name = self.names.normalize(listing.publisher)
            if name:
                sets.setdefault(listing.provider, set()).add(name)
        self.logger.debug("Dated publishers of %d marketplaces at the end of %d read.", len(sets), year)
        return sets

    def reach(self, listings: List[MarketplaceListing], live: Publishers) -> List[MarketplaceReach]:
        """Describe each marketplace today.

        Args:
            listings (List[MarketplaceListing]): The listings.
            live (Publishers): The publishers of each marketplace today.

        Returns:
            List[MarketplaceReach]: One row per marketplace with live listings, in provider order.
        """
        counts: Counter[CloudProvider] = Counter()
        dated: Counter[CloudProvider] = Counter()
        first: Dict[CloudProvider, int] = {}
        for listing in listings:
            if listing.year is not None:
                first[listing.provider] = min(first.get(listing.provider, listing.year), listing.year)
            if listing.deleted is None:
                counts[listing.provider] += 1
                dated[listing.provider] += listing.year is not None
        homes: Counter[str] = Counter(name for names in live.values() for name in names)
        leaders = set(self.config.leaders)
        rows: List[MarketplaceReach] = []
        for provider in CloudProvider:
            mine = live.get(provider)
            if not mine:
                continue
            others = set().union(*(live.get(leader, set()) for leader in leaders if leader is not provider))
            rows.append(
                MarketplaceReach(
                    provider=provider,
                    listings=counts[provider],
                    dated=dated[provider],
                    first_year=first.get(provider),
                    publishers=len(mine),
                    multihomed=sum(1 for name in mine if homes[name] > 1),
                    on_leaders=len(mine & others),
                )
            )
        self.logger.info("Reach of %d marketplaces measured.", len(rows))
        return rows

    def today(self, live: Publishers) -> List[PublisherShare]:
        """Measure the publishers every ordered pair of marketplaces shares today.

        Args:
            live (Publishers): The publishers of each marketplace today.

        Returns:
            List[PublisherShare]: One row per ordered pair, in provider order.
        """
        names = [provider for provider in CloudProvider if live.get(provider)]
        shares = [
            self._share(provider, rival, live, None) for provider in names for rival in names if provider is not rival
        ]
        self.logger.debug("Shared publishers of %d marketplace pairs measured today.", len(shares))
        return shares

    def degrees(self, live: Publishers) -> List[MultihomingDegree]:
        """Count the publishers by the number of marketplaces they list on today.

        Args:
            live (Publishers): The publishers of each marketplace today.

        Returns:
            List[MultihomingDegree]: One row per number of marketplaces, from one up.
        """
        homes: Counter[str] = Counter(name for names in live.values() for name in names)
        degrees: Counter[int] = Counter(homes.values())
        self.logger.debug("Multihoming degrees of %d publishers counted: %d degrees.", len(homes), len(degrees))
        return [MultihomingDegree(marketplaces=count, publishers=degrees[count]) for count in sorted(degrees)]

    def series(self, listings: List[MarketplaceListing]) -> List[PublisherShare]:
        """Measure the publishers the configured pairs share at the end of each year.

        Args:
            listings (List[MarketplaceListing]): The listings.

        Returns:
            List[PublisherShare]: One row per pair and year where both marketplaces have enough dated publishers.
        """
        followed = {provider for pair in self.config.pairs for provider in (pair.provider, pair.rival)}
        kept = [listing for listing in listings if listing.provider in followed and listing.year is not None]
        years = [listing.year for listing in kept if listing.year is not None]
        if not years:
            self.logger.warning("No dated listing on the marketplaces of the pairs: no yearly series.")
            return []
        shares: List[PublisherShare] = []
        for year in range(self.config.first_year, max(years) + 1):
            sets = self.dated(kept, year)
            for pair in self.config.pairs:
                mine, theirs = sets.get(pair.provider, set()), sets.get(pair.rival, set())
                if len(mine) >= self.config.min_publishers and len(theirs) >= self.config.min_publishers:
                    shares.append(self._share(pair.provider, pair.rival, sets, year))
        self.logger.info("%d yearly shares of the pairs measured.", len(shares))
        return shares
