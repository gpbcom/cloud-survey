from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, List, Optional

# First Party Imports.
from analytics.prices.costing.price_converter import PriceConverter
from models.cloud.prices.analysis.unit_price import UnitPrice
from storage.repositories.prices.analysis.price_analysis_queries import UnitStat
from storage.storage import Storage


class UnitPriceComparer:
    """Compare the price per normalized unit of the services equivalent to a concept, across providers.

    Attributes:
        storage (Storage): The open storage.
        logger (Logger): The comparer logger.

    Notes:
        For each product of the concept (Correspondences tab), its current on-demand prices are summarized per unit
        and currency (cheapest and median of `price / unit_factor`). The unit with the most prices is the one
        compared (e.g. the hourly price of the instances of a compute service), converted to the currency asked
        at the latest exchange rates. A product without on-demand price, or whose currency has no rate, is left
        out.
    """

    def __init__(self, storage: Storage, logger: Optional[Logger] = None) -> None:
        """Initialize the comparer.

        Args:
            storage (Storage): The open storage.
            logger (Optional[Logger]): The comparer logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.logger.debug("Unit price comparer ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _main_groups(self, stats: List[UnitStat]) -> Dict[int, UnitStat]:
        """Keep, for each product, its unit and currency with the most prices.

        Args:
            stats (List[UnitStat]): The summaries of the products, by unit and currency.

        Returns:
            Dict[int, UnitStat]: The summary kept, by product.
        """
        kept: Dict[int, UnitStat] = {}
        for stat in stats:
            if stat[0] not in kept or stat[3] > kept[stat[0]][3]:
                kept[stat[0]] = stat
        self.logger.debug("Main unit kept for %d products out of %d summaries.", len(kept), len(stats))
        return kept

    ############################
    # Publicly Exposed Methods #
    ############################

    async def compare(self, concept_id: int, currency: str = "USD") -> List[UnitPrice]:
        """Compare the unit prices of the products of a concept.

        Args:
            concept_id (int): The concept.
            currency (str): The currency of the comparison.

        Returns:
            List[UnitPrice]: One per product with prices, ordered by unit then cheapest price.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        self.logger.debug("Comparing the unit prices of the concept %d in %s.", concept_id, currency)
        products = await self.storage.price_analysis.concept_products(concept_id)
        if not products:
            self.logger.warning("The concept %d has no product to compare.", concept_id)
            return []
        names = {product_id: (name, provider) for product_id, name, provider in products}
        stats = await self.storage.price_analysis.unit_stats(list(names))
        converter = PriceConverter(await self.storage.fx.list(), self.logger)
        compared: List[UnitPrice] = []
        for product_id, (_, unit, source, count, cheapest, median, region) in self._main_groups(stats).items():
            low, middle = converter.convert(cheapest, source, currency), converter.convert(median, source, currency)
            if low is None or middle is None:
                self.logger.warning("The %s prices of the product %d cannot be converted.", source, product_id)
                continue
            name, provider = names[product_id]
            compared.append(
                UnitPrice(
                    provider=provider,
                    product=name,
                    product_id=product_id,
                    unit=unit,
                    cheapest=low,
                    median=middle,
                    currency=currency,
                    prices=count,
                    region=region or "global",
                )
            )
        compared.sort(key=lambda price: (price.unit.value, price.cheapest))
        self.logger.info("%d of %d products of the concept %d compared.", len(compared), len(names), concept_id)
        return compared
