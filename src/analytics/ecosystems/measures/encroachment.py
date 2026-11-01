from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional, Set, Tuple

# First Party Imports.
from analytics.ecosystems.measures.publisher_names import PublisherNames
from models.cloud.enums import CloudProvider
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.ecosystems.data.platform_product import PlatformProduct
from models.ecosystems.enums import Precedence
from models.ecosystems.results.category_precedence import CategoryPrecedence
from models.ecosystems.results.encroachment_year import EncroachmentYear

type PartnerCategories = Tuple[Dict[str, Set[str]], Dict[str, int]]


class Encroachment:
    """Compare a platform's own launches with its partners' listings, category by category: who entered first.

    Attributes:
        config (EcosystemConfig): The scope of the analysis.
        names (PublisherNames): The comparer of the publisher names (and of the platform's own publishers).
        logger (Logger): The measure logger.

    Notes:
        - The partners are the publishers of the platform's marketplace, its own publishers aside. A partner entered
          a category in the year of its earliest dated listing there, live or delisted. The platform entered it in
          the year of its earliest dated product there.
        - Marketplace dates are those of the listings still published, so a partner's year is a late bound: a
          partners-first category is certain, a platform-first one may hide an older, delisted partner. The dates
          become usable in the year the marketplace reaches `min_publishers` dated partners: a platform entry before
          it is `before-dates`, not platform-first.
        - A launch encroaches when it falls in a category where a partner had a dated listing in an earlier year.
          The yearly share is computed only from the year after the dates become usable, so that "no partner yet" is
          not just "no date yet". It is read against the share of the platform's categories its partners held: launches
          ignoring the partners would fall in their categories at that rate.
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

    def _partners(self, provider: CloudProvider, listings: List[MarketplaceListing]) -> PartnerCategories:
        """Gather the partners of a platform by category.

        Args:
            provider (CloudProvider): The platform.
            listings (List[MarketplaceListing]): Every listing.

        Returns:
            PartnerCategories: The partner publishers of each category, and the year of their earliest dated listing
                in it.
        """
        excluded = set(self.config.excluded_categories)
        publishers: Dict[str, Set[str]] = {}
        first: Dict[str, int] = {}
        for listing in listings:
            if listing.provider is not provider:
                continue
            name = self.names.normalize(listing.publisher)
            if not name or self.names.own(provider, name):
                continue
            for category in listing.categories:
                if category in excluded:
                    continue
                publishers.setdefault(category, set()).add(name)
                if listing.year is not None:
                    first[category] = min(first.get(category, listing.year), listing.year)
        self.logger.debug(
            "Partners of %s gathered: %d categories, %d of them dated.", provider.value, len(publishers), len(first)
        )
        return publishers, first

    def _observable(self, provider: CloudProvider, listings: List[MarketplaceListing]) -> Optional[int]:
        """Find the first year the platform's marketplace has enough dated partners.

        Args:
            provider (CloudProvider): The platform.
            listings (List[MarketplaceListing]): Every listing.

        Returns:
            Optional[int]: The year, `None` when it never has enough.
        """
        entries: Dict[str, int] = {}
        for listing in listings:
            if listing.provider is not provider or listing.year is None:
                continue
            name = self.names.normalize(listing.publisher)
            if name and not self.names.own(provider, name):
                entries[name] = min(entries.get(name, listing.year), listing.year)
        years = sorted(entries.values())
        if len(years) < self.config.min_publishers:
            self.logger.debug("Too few dated partners on the marketplace of %s.", provider.value)
            return None
        return years[self.config.min_publishers - 1]

    def _precedence(
        self, partners: int, products: int, partner: Optional[int], own: Optional[int], start: Optional[int]
    ) -> Precedence:
        """Tell who entered a category first.

        Args:
            partners (int): The partner publishers in it.
            products (int): The platform's products in it.
            partner (Optional[int]): The partners' first dated year.
            own (Optional[int]): The platform's first dated year.
            start (Optional[int]): The year the marketplace's dates become usable, `None` when they never do.

        Returns:
            Precedence: Who came first.
        """
        match products, partners, partner, own:
            case 0, _, _, _:
                return Precedence.PARTNERS_ONLY
            case _, 0, _, _:
                return Precedence.PLATFORM_ONLY
            case _, _, int() as first_partner, int() as first_own if first_partner < first_own:
                return Precedence.PARTNERS_FIRST
            case _, _, int(), int() as first_own if start is None or first_own < start:
                return Precedence.BEFORE_DATES
            case _, _, int() as first_partner, int() as first_own:
                return Precedence.SAME_YEAR if first_partner == first_own else Precedence.PLATFORM_FIRST
            case _:
                return Precedence.UNDATED

    ############################
    # Publicly Exposed Methods #
    ############################

    def measure(
        self, provider: CloudProvider, listings: List[MarketplaceListing], products: List[PlatformProduct]
    ) -> Tuple[List[CategoryPrecedence], List[EncroachmentYear]]:
        """Compare a platform's launches with its partners' listings.

        Args:
            provider (CloudProvider): The platform.
            listings (List[MarketplaceListing]): Every listing.
            products (List[PlatformProduct]): Every platform product.

        Returns:
            Tuple[List[CategoryPrecedence], List[EncroachmentYear]]: Who entered each category first, in category
                order, and the platform's yearly launches into its partners' categories.
        """
        self.logger.debug("Measuring the encroachment of %s over %d listings.", provider.value, len(listings))
        publishers, partner_first = self._partners(provider, listings)
        own = [product for product in products if product.provider is provider]
        counts: Dict[str, int] = {}
        own_first: Dict[str, int] = {}
        for product in own:
            for category in product.categories:
                counts[category] = counts.get(category, 0) + 1
                if product.year is not None:
                    own_first[category] = min(own_first.get(category, product.year), product.year)
        start = self._observable(provider, listings)
        precedences = [
            CategoryPrecedence(
                provider=provider,
                category=category,
                partners=len(publishers.get(category, set())),
                products=counts.get(category, 0),
                partner_year=partner_first.get(category),
                platform_year=own_first.get(category),
                precedence=self._precedence(
                    len(publishers.get(category, set())),
                    counts.get(category, 0),
                    partner_first.get(category),
                    own_first.get(category),
                    start,
                ),
            )
            for category in sorted({*publishers, *counts})
        ]
        launches = [product.year for product in own if product.year is not None]
        years: List[EncroachmentYear] = []
        if start is None or not launches:
            self.logger.warning(
                "The yearly encroachment of %s is not measured: %s.",
                provider.value,
                "its marketplace never has enough dated partners" if start is None else "it has no dated launch",
            )
        if start is not None and launches:
            for year in range(max(start + 1, self.config.first_year), max(launches) + 1):
                launched = [product for product in own if product.year == year]
                if not launched:
                    continue
                into = sum(
                    1
                    for product in launched
                    if any(partner_first.get(category, year) < year for category in product.categories)
                )
                held = sum(1 for category in counts if partner_first.get(category, year) < year)
                years.append(
                    EncroachmentYear(
                        provider=provider,
                        year=year,
                        launches=len(launched),
                        into_partners=into,
                        share=into / len(launched),
                        held=held / len(counts),
                    )
                )
        self.logger.info(
            "Encroachment of %s measured: %d categories, %d years.", provider.value, len(precedences), len(years)
        )
        return precedences, years
