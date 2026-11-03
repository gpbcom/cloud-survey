from __future__ import annotations

# Standard Library Imports.
import json
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.benchmark.sources.base_reference_source import BaseReferenceSource
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import PriceUnit
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.enums import BenchmarkSource


class InfracostSource(BaseReferenceSource):
    """The Infracost Cloud Pricing API, asked instance by instance for the stored AWS instances picked.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        KEY_HEADER (ClassVar[str]): The header carrying the API key.

    Notes:
        The query template of the configuration has `{item}` and `{region}` filled. The API key travels in a header,
        never logged nor kept: the cached answer is named by the query alone.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.INFRACOST
    KEY_HEADER: ClassVar[str] = "X-Api-Key"

    def __init__(self, fetcher: ReferenceFetcher, logger: Optional[Logger] = None) -> None:
        """Initialize the source.

        Args:
            fetcher (ReferenceFetcher): Downloads its files and answers.
            logger (Optional[Logger]): The source logger, this module's by default.
        """
        super().__init__(fetcher, logger if logger else getLogger(__name__))
        self.logger.debug("The %s reference source is ready.", self.SOURCE.value)

    ############################
    # Internal Helpers Methods #
    ############################

    def _usd(self, document: JsonValue) -> JsonValue:
        """Read the on-demand price of an answer.

        Args:
            document (JsonValue): The answer.

        Returns:
            JsonValue: The US dollar price as written, `None` when there is none.
        """
        data = document.get("data") if isinstance(document, dict) else None
        products = data.get("products") if isinstance(data, dict) else None
        product = products[0] if isinstance(products, list) and products and isinstance(products[0], dict) else {}
        prices = product.get("prices")
        price = prices[0] if isinstance(prices, list) and prices and isinstance(prices[0], dict) else {}
        usd = price.get("USD")
        if usd is None:
            self.logger.debug("An Infracost answer holds no US dollar price.")
        return usd

    ############################
    # Publicly Exposed Methods #
    ############################

    async def references(
        self, config: ReferenceSourceConfig, wanted: List[Tuple[str, str]], key: Optional[str]
    ) -> List[ReferencePrice]:
        """Ask the API the on-demand Linux price of each instance and region picked.

        Args:
            config (ReferenceSourceConfig): The source (its query template).
            wanted (List[Tuple[str, str]]): The stored instance types and regions picked.
            key (Optional[str]): The API key.

        Returns:
            List[ReferencePrice]: The prices found.

        Raises:
            BenchmarkSourceError: If there is no key or query, or the API cannot be read.
        """
        if not key or not config.query:
            self.logger.error("The Infracost API needs an API key and a query template.")
            raise BenchmarkSourceError(self.SOURCE.value, "no API key or no query template")
        provider = self._provider(config, "aws")
        url = self._url(config, "graphql")
        prices: List[ReferencePrice] = []
        if not wanted:
            self.logger.warning("No stored AWS instance picked: the Infracost API is not asked.")
        for item, region in wanted:
            self.logger.debug("Asking Infracost for %s in %s.", item, region)
            query = config.query.replace("{item}", item.replace('"', "")).replace("{region}", region.replace('"', ""))
            document = await self.fetcher.json(
                url, headers={self.KEY_HEADER: key}, payload=json.dumps({"query": query})
            )
            price = self._reference(provider, item, region, PriceUnit.HOUR, self._usd(document), "USD")
            if price is not None:
                prices.append(price)
            else:
                self.logger.warning("Infracost has no on-demand Linux price of %s in %s.", item, region)
        self.logger.info("%d Infracost prices read for %d instances and regions.", len(prices), len(wanted))
        return prices
