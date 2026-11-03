from __future__ import annotations

# Standard Library Imports.
import re
from decimal import Decimal
from logging import Logger, getLogger
from typing import ClassVar, Dict, List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue

# First Party Imports.
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.benchmark.sources.base_reference_source import BaseReferenceSource
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.enums import BenchmarkSource


class GoogleBillingSource(BaseReferenceSource):
    """The Google Cloud Billing Catalog API: the core and memory prices of the Compute Engine machine families.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        COMPONENT (ClassVar[re.Pattern[str]]): A machine component's description (`N2 Instance Core running in`).
        ON_DEMAND (ClassVar[str]): The usage type of an on-demand price.
        PAGE_SIZE (ClassVar[str]): The SKUs asked per page.
        MAX_PAGES (ClassVar[int]): The most pages read.
        NANOS (ClassVar[Decimal]): The nanos of a unit.

    Notes:
        - Each component is named `<family>-core` or `<family>-ram`, as the stored components are, and priced at the
          last tier of its rate (the first tiers of some are free) in each region it serves.
        - The API key is a query parameter: it is left out of the cache names and of the logs.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.GOOGLE_BILLING
    COMPONENT: ClassVar[re.Pattern[str]] = re.compile(
        r"^([A-Za-z0-9]+) (?:AMD |Arm |Predefined )?Instance (Core|Ram) running in "
    )
    ON_DEMAND: ClassVar[str] = "OnDemand"
    PAGE_SIZE: ClassVar[str] = "5000"
    MAX_PAGES: ClassVar[int] = 40
    NANOS: ClassVar[Decimal] = Decimal(1000000000)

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

    def _rate(self, sku: Dict[str, JsonValue]) -> Optional[Tuple[Decimal, str]]:
        """Read the price of a SKU: the last tier of its first pricing.

        Args:
            sku (Dict[str, JsonValue]): The SKU.

        Returns:
            Optional[Tuple[Decimal, str]]: The price and its currency, `None` when it has none.
        """
        infos = sku.get("pricingInfo")
        info = infos[0] if isinstance(infos, list) and infos and isinstance(infos[0], dict) else {}
        expression = info.get("pricingExpression")
        rates = expression.get("tieredRates") if isinstance(expression, dict) else None
        last = rates[-1] if isinstance(rates, list) and rates and isinstance(rates[-1], dict) else {}
        price = last.get("unitPrice")
        if not isinstance(price, dict):
            self.logger.debug("The SKU %s has no unit price.", sku.get("skuId"))
            return None
        units = self._decimal(price.get("units") or 0) or Decimal(0)
        nanos = self._decimal(price.get("nanos") or 0) or Decimal(0)
        return units + nanos / self.NANOS, str(price.get("currencyCode") or "")

    def _prices(self, sku: JsonValue, config: ReferenceSourceConfig, provider: CloudProvider) -> List[ReferencePrice]:
        """Read the on-demand prices of a machine component SKU in the regions configured.

        Args:
            sku (JsonValue): The SKU.
            config (ReferenceSourceConfig): The source (the regions read).
            provider (CloudProvider): The provider.

        Returns:
            List[ReferencePrice]: One price per region, none when the SKU is not a machine component.
        """
        if not isinstance(sku, dict):
            return []
        found = self.COMPONENT.match(str(sku.get("description") or ""))
        category = sku.get("category")
        usage = category.get("usageType") if isinstance(category, dict) else None
        rate = self._rate(sku)
        regions = sku.get("serviceRegions")
        if found is None or usage != self.ON_DEMAND or rate is None or not isinstance(regions, list):
            if found is not None:
                self.logger.debug("The component SKU %r is left out (usage %s).", sku.get("description"), usage)
            return []
        item = f"{found.group(1).lower()}-{'core' if found.group(2) == 'Core' else 'ram'}"
        prices: List[ReferencePrice] = []
        for region in regions:
            if config.regions and region not in config.regions:
                continue
            price = self._reference(provider, item, str(region), PriceUnit.HOUR, str(rate[0]), rate[1])
            if price is not None:
                prices.append(price)
        return prices

    ############################
    # Publicly Exposed Methods #
    ############################

    async def references(
        self, config: ReferenceSourceConfig, wanted: List[Tuple[str, str]], key: Optional[str]
    ) -> List[ReferencePrice]:
        """Read every page of the Compute Engine SKUs and keep the machine components.

        Args:
            config (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): Unused (every component is read).
            key (Optional[str]): The API key.

        Returns:
            List[ReferencePrice]: The component prices.

        Raises:
            BenchmarkSourceError: If there is no key, or the API cannot be read or understood.
        """
        if not key:
            self.logger.error("The Google Cloud Billing API needs an API key.")
            raise BenchmarkSourceError(self.SOURCE.value, "no API key")
        provider = self._provider(config, "gcp")
        url = self._url(config, "skus")
        prices: List[ReferencePrice] = []
        token = ""
        for page in range(self.MAX_PAGES):
            parameters = {"key": key, "pageSize": self.PAGE_SIZE, **({"pageToken": token} if token else {})}
            document = await self.fetcher.json(url, parameters, hidden=("key",))
            skus = document.get("skus") if isinstance(document, dict) else None
            if not isinstance(skus, list):
                self.logger.error("The Google Cloud Billing API answered page %d without a skus list.", page + 1)
                raise BenchmarkSourceError(self.SOURCE.value, "the answer has no skus list")
            before = len(prices)
            for sku in skus:
                prices.extend(self._prices(sku, config, provider))
            self.logger.debug("Page %d: %d SKUs, %d component prices.", page + 1, len(skus), len(prices) - before)
            token = str(document.get("nextPageToken") or "") if isinstance(document, dict) else ""
            if not token:
                break
        else:
            self.logger.warning(
                "The Google Cloud Billing API has more than %d pages: the rest is left.", self.MAX_PAGES
            )
        if not prices:
            self.logger.warning("No Google machine component price was read from the Billing API.")
        self.logger.info("%d Google machine component prices read.", len(prices))
        return prices
