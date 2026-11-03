from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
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


class AzureRetailSource(BaseReferenceSource):
    """The Azure Retail Prices API, asked machine by machine for the stored Azure machines picked.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        FILTER (ClassVar[str]): The filter of one machine's consumption prices in one region.
        SERVICE (ClassVar[str]): The service of the machines.
        HOUR (ClassVar[str]): The unit of an hourly price.

    Notes:
        A machine has several consumption meters in a region (Linux, Windows, spot, low priority): the labels
        matching `exclude` are left out, so the Linux on-demand price is the one kept.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.AZURE_RETAIL
    FILTER: ClassVar[str] = "armSkuName eq '{item}' and armRegionName eq '{region}' and priceType eq 'Consumption'"
    SERVICE: ClassVar[str] = "Virtual Machines"
    HOUR: ClassVar[str] = "1 Hour"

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

    def _kept(self, row: Dict[str, JsonValue], exclude: Optional[re.Pattern[str]]) -> bool:
        """Tell whether a row of the API is a Linux on-demand machine price.

        Args:
            row (Dict[str, JsonValue]): The row.
            exclude (Optional[re.Pattern[str]]): The pattern of the labels left out.

        Returns:
            bool: Whether it is kept.
        """
        label = " ".join(str(row.get(field) or "") for field in ("skuName", "productName", "meterName"))
        if row.get("serviceName") != self.SERVICE or row.get("unitOfMeasure") != self.HOUR:
            return False
        return exclude is None or not exclude.search(label)

    def _prices(
        self, document: JsonValue, provider: CloudProvider, exclude: Optional[re.Pattern[str]]
    ) -> List[ReferencePrice]:
        """Read the Linux on-demand prices of an answer.

        Args:
            document (JsonValue): The answer.
            provider (CloudProvider): The provider.
            exclude (Optional[re.Pattern[str]]): The pattern of the labels left out.

        Returns:
            List[ReferencePrice]: Its prices.

        Raises:
            BenchmarkSourceError: If the answer has no `Items` list.
        """
        rows = document.get("Items") if isinstance(document, dict) else None
        if not isinstance(rows, list):
            self.logger.error("The Azure Retail Prices API answered without an Items list.")
            raise BenchmarkSourceError(self.SOURCE.value, "the answer has no Items list")
        prices: List[ReferencePrice] = []
        left = 0
        for row in rows:
            if not isinstance(row, dict) or not self._kept(row, exclude):
                left += 1
                continue
            effective = str(row.get("effectiveStartDate") or "")[:10]
            price = self._reference(
                provider,
                str(row.get("armSkuName") or ""),
                str(row.get("armRegionName") or ""),
                PriceUnit.HOUR,
                row.get("retailPrice"),
                str(row.get("currencyCode") or ""),
                (None, None, None, date.fromisoformat(effective) if len(effective) == 10 else None),
            )
            if price is not None:
                prices.append(price)
        self.logger.debug(
            "%d Azure rows answered: %d Linux on-demand prices kept, %d left out.", len(rows), len(prices), left
        )
        if rows and not prices:
            self.logger.warning("None of the %d Azure rows answered is a Linux on-demand machine price.", len(rows))
        return prices

    ############################
    # Publicly Exposed Methods #
    ############################

    async def references(
        self, config: ReferenceSourceConfig, wanted: List[Tuple[str, str]], key: Optional[str]
    ) -> List[ReferencePrice]:
        """Ask the API the Linux on-demand price of each machine and region picked.

        Args:
            config (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): The stored machines (`Standard_D2s_v3`) and regions picked.
            key (Optional[str]): Unused (the API needs no key).

        Returns:
            List[ReferencePrice]: The prices, one per machine and region at most (the lowest).

        Raises:
            BenchmarkSourceError: If the API cannot be read or understood.
        """
        provider = self._provider(config, "azure")
        url = self._url(config, "prices")
        exclude = re.compile(config.exclude) if config.exclude else None
        kept: Dict[Tuple[str, str], ReferencePrice] = {}
        if not wanted:
            self.logger.warning("No stored Azure machine picked: the Azure Retail Prices API is not asked.")
        for item, region in wanted:
            self.logger.debug("Asking the Azure Retail Prices API for %s in %s.", item, region)
            filter_text = self.FILTER.format(item=item.replace("'", ""), region=region.replace("'", ""))
            for price in self._prices(await self.fetcher.json(url, {"$filter": filter_text}), provider, exclude):
                slot = (price.item, price.region)
                if slot not in kept or price.price < kept[slot].price:
                    kept[slot] = price
        unanswered = {(item, region) for item, region in wanted} - {
            (price.item, price.region) for price in kept.values()
        }
        if unanswered:
            self.logger.warning(
                "%d Azure machines and regions have no Linux on-demand price in the API, e.g. %s in %s.",
                len(unanswered),
                *sorted(unanswered)[0],
            )
        self.logger.info("%d Azure Retail prices read for %d machines and regions.", len(kept), len(wanted))
        return list(kept.values())
