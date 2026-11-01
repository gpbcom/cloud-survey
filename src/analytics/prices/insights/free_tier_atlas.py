from __future__ import annotations

# Standard Library Imports.
import re
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Sequence, Set

# First Party Imports.
from models.cloud.enums import FreeOfferOrigin, PriceModel
from models.cloud.prices.analysis.free_offer import FreeOffer
from storage.storage import Storage


class FreeTierAtlas:
    """Gather every way the products can be used for free: free tiers, free price tiers, free statements.

    Attributes:
        ACCOUNT (ClassVar[str]): The service of an account-wide free offer (a credit).
        NOT_WORD (ClassVar[re.Pattern[str]]): The characters a name key leaves out.
        MIN_CONTAINED (ClassVar[int]): The shortest key matched by containment.
        LIMIT (ClassVar[Optional[int]]): The most free tiers read per provider.
        storage (Storage): The open storage.
        logger (Logger): The atlas logger.

    Notes:
        - The free tiers (`free_tiers`) of the providers of the products, whose service names a product (same name
          key, case and punctuation ignored, or one key containing the other, of `MIN_CONTAINED` characters at
          least, e.g. `Compute Engine` for `Google Compute Engine`) or the whole account.
        - The prices of 0 of the products, summarized per service, unit and model: a free usage tier gives the
          largest free quantity (its tier end), a free plan none.
        - The curated statements that a product is free (`conf/prices/coverage`), with their reason.
    """

    ACCOUNT: ClassVar[str] = "account"
    NOT_WORD: ClassVar[re.Pattern[str]] = re.compile(r"[\W_]+")
    MIN_CONTAINED: ClassVar[int] = 5
    LIMIT: ClassVar[Optional[int]] = None

    def __init__(self, storage: Storage, logger: Optional[Logger] = None) -> None:
        """Initialize the atlas.

        Args:
            storage (Storage): The open storage.
            logger (Optional[Logger]): The atlas logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.logger.debug("Free-tier atlas ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _key(self, name: str) -> str:
        """Normalize a name to compare it.

        Args:
            name (str): A service or product name.

        Returns:
            str: Its key, case and punctuation left out.
        """
        return self.NOT_WORD.sub("", name.casefold())

    def _names(self, service: str, keys: Set[str]) -> bool:
        """Tell whether a free tier service names one of the products.

        Args:
            service (str): The service of the free tier.
            keys (Set[str]): The keys of the product names.

        Returns:
            bool: Whether its key is a product key, or contains one or is contained in one (long enough).
        """
        key = self._key(service)
        if key in keys:
            return True
        if len(key) < self.MIN_CONTAINED:
            return False
        return any(len(other) >= self.MIN_CONTAINED and (other in key or key in other) for other in keys)

    async def _free_tiers(self, providers: Set[str], names: Set[str]) -> List[FreeOffer]:
        """Read the free tiers of the providers that apply to the products named or to the whole account.

        Args:
            providers (Set[str]): The providers.
            names (Set[str]): The keys of the product names (`_key`).

        Returns:
            List[FreeOffer]: The free tiers.
        """
        tiers = await self.storage.free_tiers.list({"provider": sorted(providers)}, limit=self.LIMIT)
        offers = [
            FreeOffer(
                provider=tier.provider,
                service=tier.service,
                kind=tier.kind.value,
                quantity=tier.quantity,
                unit=tier.unit,
                period=tier.period,
                conditions=tier.conditions,
                source_url=tier.source_url,
                origin=FreeOfferOrigin.FREE_TIER,
            )
            for tier in tiers
            if tier.service == self.ACCOUNT or self._names(tier.service, names)
        ]
        if not offers:
            self.logger.info("No free tier of %s applies to the products.", ", ".join(sorted(providers)))
        self.logger.debug("%d of %d free tiers apply to the products.", len(offers), len(tiers))
        return offers

    ############################
    # Publicly Exposed Methods #
    ############################

    async def atlas(self, product_ids: Sequence[int]) -> List[FreeOffer]:
        """Gather the free offers of products.

        Args:
            product_ids (Sequence[int]): The catalogue products.

        Returns:
            List[FreeOffer]: Their free offers, the free tiers first.

        Raises:
            StorageReadError: If the prices or free tiers cannot be read.
        """
        self.logger.debug("Gathering the free offers of %d products.", len(product_ids))
        products = await self.storage.price_analysis.products(product_ids)
        if not products:
            self.logger.warning("None of the %d products asked is known.", len(product_ids))
            return []
        providers = {provider for _, provider in products.values()}
        offers = await self._free_tiers(providers, {self._key(name) for name, _ in products.values()})
        for (
            product_id,
            service,
            unit,
            model,
            _,
            quantity,
            source,
            stated,
            reason,
        ) in await self.storage.price_analysis.zero_prices(list(products)):
            name, provider = products[product_id]
            offers.append(
                FreeOffer(
                    provider=provider,
                    service=name if stated else service,
                    kind=PriceModel.FREE.value if stated else model,
                    quantity=quantity,
                    unit=None if stated else unit,
                    conditions=reason,
                    source_url=source.split("#")[0],
                    origin=FreeOfferOrigin.STATEMENT if stated else FreeOfferOrigin.ZERO_PRICE,
                )
            )
        self.logger.info("%d free offers of %d products.", len(offers), len(products))
        return offers
