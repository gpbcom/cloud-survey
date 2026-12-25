from __future__ import annotations

# Standard Library Imports.
from datetime import date
from logging import Logger, getLogger
from typing import Callable, Dict, Iterator, List, Optional, Set

# First Party Imports.
from scripts.research.regulation_paper.checks.pricing.offer_prices import OfferPrices
from scripts.research.regulation_paper.db.readers.item_price_reader import ItemPriceReader
from scripts.research.regulation_paper.db.readers.profile_reader import ProfileReader
from scripts.research.regulation_paper.models.costs.profile_cost import ProfileCost
from scripts.research.regulation_paper.models.costs.profile_cost_set import ProfileCostSet
from scripts.research.regulation_paper.models.data.usage_item import UsageItem
from scripts.research.regulation_paper.models.data.usage_profile import UsageProfile
from scripts.research.regulation_paper.models.enums import PriceUnit


class UseCaseCoster:
    """Price every use case of the database at every provider, from the stored list prices.

    Attributes:
        prices (OfferPrices): Each provider's egress and storage offers, which price those items.
        items (ItemPriceReader): Reads the cheapest unit price of the other items.
        profiles (ProfileReader): Reads the use cases.
        progress (Callable[[str], None]): Receives the progress lines.
        unit_prices (Dict[str, Dict[str, float]]): The US dollars per unit at each provider, by item price key.
        priced (Optional[ProfileCostSet]): The costs, once priced.
        logger (Logger): The coster logger.

    Notes:
        Each item is priced at the provider's cheapest matching price, in any region:
        - an item of an egress or storage concept of `offers.yaml`, at the provider's offer there.
        - any other item, at the cheapest current first-tier price of its concept (see `ItemPriceReader`).
        An item without price is replaced by its fallbacks. A required item that no provider prices at all, and an
        optional item that some compared provider does not price, are left out of every bill and reported. A
        required item that some providers price and others do not keeps the others out of that use case, so every
        bill compared covers the same items.
    """

    def __init__(
        self,
        prices: OfferPrices,
        items: ItemPriceReader,
        profiles: ProfileReader,
        progress: Optional[Callable[[str], None]] = None,
        logger: Optional[Logger] = None,
    ) -> None:
        """Initialize the coster, without pricing yet.

        Args:
            prices (OfferPrices): Each provider's egress and storage offers.
            items (ItemPriceReader): Reads the cheapest unit price of the other items.
            profiles (ProfileReader): Reads the use cases.
            progress (Optional[Callable[[str], None]]): Receives the progress lines.
            logger (Optional[Logger]): The coster logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.prices = prices
        self.items = items
        self.profiles = profiles
        self.progress = progress if progress else (lambda line: None)
        self.unit_prices: Dict[str, Dict[str, float]] = {}
        self.priced: Optional[ProfileCostSet] = None

    ############################
    # Internal Helpers Methods #
    ############################

    def _walk(self, items: List[UsageItem]) -> Iterator[UsageItem]:
        """Walk items and their fallbacks.

        Args:
            items (List[UsageItem]): The items.

        Yields:
            UsageItem: Each item, then its fallbacks.
        """
        self.logger.debug("Walk items and their fallbacks (items=%d).", len(items))
        for item in items:
            yield item
            yield from self._walk(item.fallbacks)

    def _offered(self, item: UsageItem) -> bool:
        """Tell whether an item is priced by the offers of `offers.yaml`.

        Args:
            item (UsageItem): The item.

        Returns:
            bool: Whether its concept is an egress or a storage concept of the catalogue.
        """
        self.logger.debug("Tell whether an item is priced by the offers of `offers.yaml`.")
        catalog = self.prices.catalog
        return item.concept in catalog.egress_concepts or item.concept in catalog.storage_concepts

    async def _load(self, profiles: List[UsageProfile]) -> None:
        """Read the cheapest unit price of every item of the use cases not priced by an offer.

        Args:
            profiles (List[UsageProfile]): The use cases.

        Raises:
            DatabaseError: If the prices cannot be read.
        """
        self.logger.debug(
            "Read the cheapest unit price of every item of the use cases not priced by an offer (profiles=%d).",
            len(profiles),
        )
        unique = {
            item.price_key(): item
            for profile in profiles
            for item in self._walk(profile.items)
            if not self._offered(item) and (item.concept or item.family)
        }
        keys = list(unique)
        for price in await self.items.cheapest([unique[key] for key in keys]):
            self.unit_prices.setdefault(keys[price.item], {})[price.provider] = price.usd_per_unit

    def _item(self, item: UsageItem, provider: str) -> Optional[float]:
        """Price an item at a provider, its fallbacks if it has no price.

        Args:
            item (UsageItem): The item.
            provider (str): The provider.

        Returns:
            Optional[float]: Its monthly cost in US dollars, `None` without price.
        """
        self.logger.debug("Price an item at a provider, its fallbacks if it has no price (provider=%s).", provider)
        catalog = self.prices.catalog
        cost: Optional[float] = None
        if item.concept in catalog.storage_concepts:
            cost = self.prices.latest_cost(self.prices.storage_of(provider), item.quantity)
        elif item.concept in catalog.egress_concepts:
            cost = self.prices.export_cost(provider, item.quantity)
        elif provider in self.unit_prices.get(item.price_key(), {}):
            cost = self.unit_prices[item.price_key()][provider] * item.quantity
        if cost is None and item.fallbacks:
            replaced = [self._item(fallback, provider) for fallback in item.fallbacks]
            cost = None if any(part is None for part in replaced) else sum(part or 0.0 for part in replaced)
        return cost

    def _profile(self, profile: UsageProfile, providers: List[str], unpriced: Set[str]) -> List[ProfileCost]:
        """Price a use case on the same items at every provider pricing them.

        Args:
            profile (UsageProfile): The use case.
            providers (List[str]): The providers.
            unpriced (Set[str]): Receives the concepts of the items left out of every bill.

        Returns:
            List[ProfileCost]: Its cost at each provider pricing it.

        Notes:
            A required item no provider prices is left out of every bill, and the providers compared are those pricing
            every other required item. An optional item stays only where every provider compared prices it, so it
            never makes one provider dearer than another that lacks it.
        """
        self.logger.debug(
            "Price a use case on the same items at every provider pricing them (profile=%s, providers=%d).",
            profile.name,
            len(providers),
        )
        parts = {provider: [self._item(item, provider) for item in profile.items] for provider in providers}
        required = []
        for position, item in enumerate(profile.items):
            if all(parts[provider][position] is None for provider in providers):
                unpriced.add(item.concept or item.family or item.label)
            elif not item.optional:
                required.append(position)
        compared = [
            provider for provider in providers if all(parts[provider][position] is not None for position in required)
        ]
        kept = list(required)
        for position, item in enumerate(profile.items):
            if item.optional and position not in kept and any(parts[p][position] is not None for p in providers):
                if compared and all(parts[provider][position] is not None for provider in compared):
                    kept.append(position)
                else:
                    unpriced.add(item.concept or item.family or item.label)
        stored = profile.stored_gib(PriceUnit.GIB_MONTH)
        costs = []
        for provider in compared:
            priced = [parts[provider][position] for position in kept]
            monthly = sum(part or 0.0 for part in priced)
            if kept and all(part is not None for part in priced) and monthly > 0:
                costs.append(
                    ProfileCost(profile=profile.name, provider=provider, monthly_usd=monthly, stored_gib=stored)
                )
        return costs

    ############################
    # Publicly Exposed Methods #
    ############################

    async def costs(self) -> ProfileCostSet:
        """Price every use case at every provider, once.

        Returns:
            ProfileCostSet: The cost of each use case at each provider pricing all its items.

        Raises:
            DatabaseError: If the use cases or the prices cannot be read.
        """
        self.logger.info("Price every use case at every provider, once.")
        if self.priced is not None:
            return self.priced
        await self.prices.load()
        profiles = await self.profiles.profiles()
        self.progress(f"Pricing {len(profiles)} use cases from the stored prices")
        await self._load(profiles)
        catalog = self.prices.catalog
        providers = sorted(
            {provider for prices in self.unit_prices.values() for provider in prices}
            | {offer.provider for offer in [*catalog.egress, *catalog.storage]}
        )
        unpriced: Set[str] = set()
        costs = [cost for profile in profiles for cost in self._profile(profile, providers, unpriced)]
        self.priced = ProfileCostSet(day=date.today(), profiles=len(profiles), costs=costs, unpriced=sorted(unpriced))
        self.logger.info(
            "%d use cases priced: %d costs at %d providers, priced nowhere: %s.",
            len(profiles),
            len(costs),
            len({cost.provider for cost in costs}),
            ", ".join(sorted(unpriced)) or "none",
        )
        return self.priced
