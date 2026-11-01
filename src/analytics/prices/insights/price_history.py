from __future__ import annotations

# Standard Library Imports.
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from models.cloud.prices.analysis.price_point import PricePoint
from models.cloud.prices.analysis.price_series import PriceSeries
from storage.storage import Storage


class PriceHistory:
    """Read how the prices of a product changed over time, one series per priced dimension.

    Attributes:
        LIMIT (ClassVar[int]): The dimensions of a product read by default.
        storage (Storage): The open storage.
        logger (Logger): The history logger.

    Notes:
        A dimension is a `sku_key` of the provider: each of its rows (the current one and the closed ones) is a
        point, from its `valid_from`. The dimensions changed most recently are read first, a product of many
        dimensions (EC2) being cut to `limit`. The history starts at the first crawl of the provider: the
        prices before it are not known.
    """

    LIMIT: ClassVar[int] = 20

    def __init__(self, storage: Storage, logger: Optional[Logger] = None) -> None:
        """Initialize the history.

        Args:
            storage (Storage): The open storage.
            logger (Optional[Logger]): The history logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.storage = storage
        self.logger.debug("Price history ready.")

    ############################
    # Publicly Exposed Methods #
    ############################

    async def product_series(self, product_id: int, limit: int = LIMIT) -> List[PriceSeries]:
        """Read the price series of a product.

        Args:
            product_id (int): The catalogue product.
            limit (int): The most dimensions read.

        Returns:
            List[PriceSeries]: One series per dimension, the most recently changed first.

        Raises:
            StorageReadError: If the prices cannot be read.
        """
        self.logger.debug("Reading the price series of the product %d (at most %d dimensions).", product_id, limit)
        dimensions = await self.storage.price_analysis.product_dimensions(product_id, limit)
        if not dimensions:
            self.logger.warning("The product %d has no price to follow.", product_id)
            return []
        keys: Dict[str, List[str]] = defaultdict(list)
        for provider, sku_key, _, _, _ in dimensions:
            keys[provider].append(sku_key)
        points: Dict[Tuple[str, str], List[Tuple[datetime, Decimal]]] = defaultdict(list)
        for provider, sku_keys in keys.items():
            for sku_key, when, price in await self.storage.price_analysis.history_points(provider, sku_keys):
                points[(provider, sku_key)].append((when, price))
        series = [
            PriceSeries(
                sku_key=sku_key,
                label=label,
                unit=unit,
                currency=currency,
                points=[PricePoint(valid_from=when, price=price) for when, price in points[(provider, sku_key)]],
            )
            for provider, sku_key, label, unit, currency in dimensions
        ]
        changed = sum(1 for one in series if len(one.points) > 1)
        self.logger.info("%d price series of the product %d, %d changed.", len(series), product_id, changed)
        return series
