from __future__ import annotations

# Standard Library Imports.
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Sequence, Tuple

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from analytics.prices.costing.price_converter import PriceConverter
from analytics.prices.costing.tier_calculator import TierCalculator
from models.cloud.enums import CloudProvider, PriceModel, PriceTerm, PriceUnit
from models.cloud.prices.profiles.price_quote import PriceQuote
from models.cloud.prices.profiles.usage_item import UsageItem
from models.cloud.prices.profiles.usage_profile import UsageProfile
from models.cloud.prices.stored.stored_price import StoredPrice
from storage.storage import Storage


class WorkloadCoster:
    """Cost a usage profile at each provider: the cheapest compliant price of each item, its tiers applied.

    Attributes:
        CANDIDATES (ClassVar[int]): The cheapest prices of an item costed over their tiers.
        COMMITTED (ClassVar[Tuple[PriceModel, ...]]): The pricing models of a commitment (a quote with a
            commitment term prices every item with them, whatever its own model).
        ANY_REGION (ClassVar[str]): The region of a quote taking the cheapest region of each item.
        EQUIVALENT_UNITS (ClassVar[Dict[PriceUnit, Tuple[Tuple[PriceUnit, Decimal], ...]]]): The other units that
            price an item of a concept, with how many of them make one unit of the item (a GiB stored for a month
            is 730 GiB-hours: Scaleway and STACKIT price their storage by the hour).
        storage (Storage): The open storage.
        calculator (TierCalculator): Costs a quantity over the tiers of a price.
        converter (Optional[PriceConverter]): Converts the costs, read once.
        logger (Logger): The coster logger.

    Notes:
        - The candidates of an item are the current prices of the provider in its unit, model and term, its typed
          minimums met (`vcpu`, `memory_gib`, `storage_gib`) and its operating system contained: those of the
          products of its concept (Correspondences tab) when it names one, else of its price family when it names
          one, else every price of the provider (a compute item then needs minimums).
        - An item of a concept takes the prices of its equivalent units too (`EQUIVALENT_UNITS`), its quantity
          converted: the breakdown gives the unit price per unit of the item and the unit of the price.
        - The cheapest candidates per normalized unit are costed over their tiers (`TierCalculator`), free tiers
          applied or not, converted to the currency asked: the cheapest cost wins.
        - A quote of a provider without candidate for an item has no total (`monthly_total` `None`), the item
          marked missing in its breakdown.
        - The quotes are cached in `price_quotes`, keyed by profile, provider, region and options. A price crawl
          clears them, and so must a change of a profile.
    """

    CANDIDATES: ClassVar[int] = 8
    COMMITTED: ClassVar[Tuple[PriceModel, ...]] = (PriceModel.RESERVED, PriceModel.SAVINGS_PLAN, PriceModel.COMMITMENT)
    ANY_REGION: ClassVar[str] = "any"
    EQUIVALENT_UNITS: ClassVar[Dict[PriceUnit, Tuple[Tuple[PriceUnit, Decimal], ...]]] = {
        PriceUnit.GIB_MONTH: ((PriceUnit.GIB_HOUR, Decimal(730)),),
    }

    def __init__(self, storage: Storage, logger: Optional[Logger] = None) -> None:
        """Initialize the coster.

        Args:
            storage (Storage): The open storage.
            logger (Optional[Logger]): The coster logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.calculator = TierCalculator()
        self.converter: Optional[PriceConverter] = None
        self.logger.debug("Workload coster ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    async def _converter(self) -> PriceConverter:
        """Read the exchange rates once.

        Returns:
            PriceConverter: The converter.
        """
        if self.converter is None:
            self.logger.debug("Reading the exchange rates of the quotes once.")
            self.converter = PriceConverter(await self.storage.fx.list())
        return self.converter

    def _options(self, free_tiers: bool, currency: str, commitment: Optional[PriceTerm]) -> str:
        """Key the options of a quote.

        Args:
            free_tiers (bool): Whether the free tiers apply.
            currency (str): The currency of the quote.
            commitment (Optional[PriceTerm]): The commitment term of every item, `None` for their own.

        Returns:
            str: The key, e.g. `free-tiers-usd` or `no-free-tiers-eur-1y`.
        """
        key = f"{'free-tiers' if free_tiers else 'no-free-tiers'}-{currency.lower()}"
        return f"{key}-{commitment.value}" if commitment else key

    async def _candidates(
        self,
        item: UsageItem,
        provider: CloudProvider,
        region: Optional[str],
        commitment: Optional[PriceTerm],
        unit: PriceUnit,
    ) -> Optional[List[StoredPrice]]:
        """List the cheapest prices of a provider for an item, in a unit.

        Args:
            item (UsageItem): The item.
            provider (CloudProvider): The provider.
            region (Optional[str]): The region, `None` for any.
            commitment (Optional[PriceTerm]): The commitment term of every item, `None` for its own model and term.
            unit (PriceUnit): The unit of the prices (that of the item, or an equivalent one).

        Returns:
            Optional[List[StoredPrice]]: The candidates, `None` when the item's concept has no product at the
                provider.
        """
        products: Optional[List[int]] = None
        if item.concept:
            products = await self.storage.price_analysis.named_concept_products(item.concept, provider.value)
            if not products:
                self.logger.info("No %s product is a %r: item %r not priced.", provider.value, item.concept, item.label)
                return None
        elif not item.family and not item.minimums:
            self.logger.warning("The item %r names no concept, family nor minimum: any price qualifies.", item.label)
        return await self.storage.price_analysis.candidates(
            provider.value,
            products,
            item.family,
            unit.value,
            [model.value for model in self.COMMITTED] if commitment else [item.model.value],
            (commitment or item.term).value,
            item.minimums,
            item.os,
            region,
            self.CANDIDATES,
        )

    async def _item_cost(
        self,
        item: UsageItem,
        provider: CloudProvider,
        region: Optional[str],
        free_tiers: bool,
        currency: str,
        commitment: Optional[PriceTerm],
    ) -> Optional[Dict[str, JsonValue]]:
        """Cost an item at a provider: its cheapest candidate over its tiers.

        Args:
            item (UsageItem): The item.
            provider (CloudProvider): The provider.
            region (Optional[str]): The region, `None` for any.
            free_tiers (bool): Whether the free tiers apply.
            currency (str): The currency of the cost.
            commitment (Optional[PriceTerm]): The commitment term of every item, `None` for its own.

        Returns:
            Optional[Dict[str, JsonValue]]: Its breakdown entry, `None` when no candidate prices it.
        """
        units: List[Tuple[PriceUnit, Decimal]] = [(item.unit, Decimal(1))]
        if item.concept:
            units += self.EQUIVALENT_UNITS.get(item.unit, ())
        converter = await self._converter()
        best: Optional[Tuple[Decimal, Decimal, StoredPrice, Decimal]] = None
        for unit, per_item in units:
            candidates = await self._candidates(item, provider, region, commitment, unit)
            if candidates is None:
                return None
            for candidate in candidates:
                tiers = await self.storage.price_analysis.tier_group(
                    provider.value, candidate.service, candidate.region, self.calculator.group(candidate.sku_key)
                )
                cost = self.calculator.cost(tiers or [candidate], item.quantity * per_item, free_tiers)
                if cost is None:
                    continue
                converted = converter.convert(cost, candidate.currency, currency)
                if converted is None:
                    self.logger.warning(
                        "The %s cost of %s cannot be converted to %s.", candidate.currency, item.label, currency
                    )
                    continue
                if best is None or converted < best[0]:
                    best = (converted, cost, candidate, per_item)
        if best is None:
            self.logger.info("No %s price for the item %r.", provider.value, item.label)
            return None
        converted, cost, chosen, per_item = best
        if chosen.unit is not item.unit:
            self.logger.info("The %s item %r is priced in %s.", provider.value, item.label, chosen.unit.value)
        return {
            "label": item.label,
            "sku_key": chosen.sku_key,
            "service": chosen.service,
            "instance_type": chosen.instance_type,
            "region": chosen.region,
            "unit": item.unit.value,
            "model": chosen.model.value,
            "term": chosen.term.value,
            "quantity": str(item.quantity),
            "unit_price": str(chosen.price / chosen.unit_factor * per_item) if chosen.price is not None else None,
            "price_unit": chosen.unit.value,
            "price_currency": chosen.currency,
            "cost": str(cost),
            "monthly_cost": str(converted),
            "source_url": chosen.source_url,
        }

    ############################
    # Publicly Exposed Methods #
    ############################

    async def quote(
        self,
        profile: UsageProfile,
        provider: CloudProvider,
        region: Optional[str] = None,
        free_tiers: bool = True,
        currency: str = "USD",
        commitment: Optional[PriceTerm] = None,
    ) -> PriceQuote:
        """Cost a usage profile at a provider (not cached).

        Args:
            profile (UsageProfile): The profile.
            provider (CloudProvider): The provider.
            region (Optional[str]): The region, `None` for the cheapest region of each item.
            free_tiers (bool): Whether the free tiers apply.
            currency (str): The currency of the quote.
            commitment (Optional[PriceTerm]): A commitment term priced for every item (reserved, savings plan or
                commitment prices of that term), `None` for the model and term of each item.

        Returns:
            PriceQuote: Its monthly cost and breakdown.
        """
        self.logger.debug(
            "Costing the %d items of %r at %s (region %s, %s, free tiers %s, commitment %s).",
            len(profile.items),
            profile.name,
            provider.value,
            region or self.ANY_REGION,
            currency,
            free_tiers,
            commitment.value if commitment else None,
        )
        breakdown: List[Dict[str, JsonValue]] = []
        total = Decimal(0)
        missing = 0
        for item in profile.items:
            entry = await self._item_cost(item, provider, region, free_tiers, currency, commitment)
            if entry is None:
                missing += 1
                breakdown.append({"label": item.label, "missing": True})
                continue
            total += Decimal(str(entry["monthly_cost"]))
            breakdown.append(entry)
        if missing:
            self.logger.warning(
                "%s: %d of %d items of %r without price.", provider.value, missing, len(breakdown), profile.name
            )
        self.logger.info(
            "%s quote of %r: %s %s a month.", provider.value, profile.name, None if missing else total, currency
        )
        return PriceQuote(
            profile=profile.name,
            provider=provider,
            region=region or self.ANY_REGION,
            options=self._options(free_tiers, currency, commitment),
            currency=currency,
            monthly_total=None if missing else total,
            breakdown=breakdown,
        )

    async def quotes(
        self,
        profile: UsageProfile,
        providers: Sequence[CloudProvider],
        free_tiers: bool = True,
        currency: str = "USD",
        region: Optional[str] = None,
        commitment: Optional[PriceTerm] = None,
    ) -> List[PriceQuote]:
        """Cost a usage profile at each provider, from the cached quotes when current (a stored profile only).

        Args:
            profile (UsageProfile): The profile.
            providers (Sequence[CloudProvider]): The providers.
            free_tiers (bool): Whether the free tiers apply.
            currency (str): The currency of the quotes.
            region (Optional[str]): The region, `None` for the cheapest region of each item.
            commitment (Optional[PriceTerm]): A commitment term priced for every item, `None` for their own.

        Returns:
            List[PriceQuote]: One quote per provider.

        Raises:
            StorageError: If the quotes cannot be read or written.
        """
        options = self._options(free_tiers, currency, commitment)
        stored = await self.storage.usage_profiles.read(profile.name) is not None
        if not stored:
            self.logger.warning("The usage profile %r is not stored: its quotes are not cached.", profile.name)
        quotes: List[PriceQuote] = []
        for provider in providers:
            if not stored:
                quotes.append(await self.quote(profile, provider, region, free_tiers, currency, commitment))
                continue
            cached = await self.storage.price_quotes.read(
                profile.name, provider.value, region or self.ANY_REGION, options
            )
            if cached is not None:
                self.logger.debug("Cached %s quote of %r used.", provider.value, profile.name)
                quotes.append(cached)
                continue
            quote = await self.quote(profile, provider, region, free_tiers, currency, commitment)
            quotes.append(await self.storage.price_quotes.create(quote))
        self.logger.info("%d quotes of %r (%s).", len(quotes), profile.name, options)
        return quotes
