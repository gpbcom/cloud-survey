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


class EuPriceIndexSource(BaseReferenceSource):
    """The EU Cloud Price Index of MoveInfra: the monthly euro prices of every server of seven providers.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.

    Notes:
        - Each provider is priced in one region (`providers[].region`), unless the configuration names the stored one
          (`region_overrides`: OVHcloud prices are the same in every EU region, stored as `global`).
        - The prices are euros per month of 730 hours, converted from US dollars at the ECB rate of the index's day
          (`fx.usdPerEur`), which the comparison uses too.
        - The providers the project does not crawl (Hetzner, UpCloud) are left out, and so are the servers whose
          name matches `exclude` (the GPU machines, whose index price includes their GPUs).
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.EU_PRICE_INDEX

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

    def _regions(self, document: Dict[str, JsonValue]) -> Dict[str, str]:
        """Read the region of each provider of the index.

        Args:
            document (Dict[str, JsonValue]): The index.

        Returns:
            Dict[str, str]: The region, by the index's provider name.
        """
        providers = document.get("providers")
        if not isinstance(providers, list):
            self.logger.warning("The EU Cloud Price Index names no provider list: no region is known.")
        rows = providers if isinstance(providers, list) else []
        return {str(row.get("id")): str(row.get("region") or "") for row in rows if isinstance(row, dict)}

    def _servers(
        self,
        servers: JsonValue,
        provider: CloudProvider,
        region: str,
        context: Tuple[str, Optional[date], JsonValue],
        exclude: Optional[re.Pattern[str]],
    ) -> List[ReferencePrice]:
        """Read the servers of a provider.

        Args:
            servers (JsonValue): Its servers.
            provider (CloudProvider): The provider.
            region (str): The stored region they are compared in.
            context (Tuple[str, Optional[date], JsonValue]): The index's currency, day and US dollars per euro.
            exclude (Optional[re.Pattern[str]]): The pattern of the server names left out (GPU machines).

        Returns:
            List[ReferencePrice]: Their monthly prices.
        """
        currency, day, rate = context
        prices: List[ReferencePrice] = []
        for server in servers if isinstance(servers, list) else []:
            if not isinstance(server, dict):
                continue
            if exclude is not None and exclude.search(str(server.get("name") or "")):
                self.logger.debug("The %s server %s is left out by its name.", provider.value, server.get("name"))
                continue
            price = self._reference(
                provider,
                str(server.get("name") or ""),
                region,
                PriceUnit.MONTH,
                server.get("monthly"),
                currency,
                (self._decimal(rate), self._decimal(server.get("vcpu")), self._decimal(server.get("memoryGiB")), day),
            )
            if price is not None:
                prices.append(price)
        return prices

    ############################
    # Publicly Exposed Methods #
    ############################

    async def references(
        self, config: ReferenceSourceConfig, wanted: List[Tuple[str, str]], key: Optional[str]
    ) -> List[ReferencePrice]:
        """Read the servers of the providers the project crawls.

        Args:
            config (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): Unused (every server is read).
            key (Optional[str]): Unused (the index needs no key).

        Returns:
            List[ReferencePrice]: The prices.

        Raises:
            BenchmarkSourceError: If the index cannot be read, or has no servers.
        """
        document = await self.fetcher.json(self._url(config, "index"))
        servers = document.get("servers") if isinstance(document, dict) else None
        if not isinstance(document, dict) or not isinstance(servers, dict):
            self.logger.error("The EU Cloud Price Index has no servers.")
            raise BenchmarkSourceError(self.SOURCE.value, "the index has no servers")
        fx = document.get("fx")
        generated = str(document.get("generated") or "")[:10]
        context = (
            str(document.get("currency") or "EUR"),
            date.fromisoformat(generated) if len(generated) == 10 else None,
            fx.get("usdPerEur") if isinstance(fx, dict) else None,
        )
        regions = self._regions(document)
        self.logger.debug(
            "EU Cloud Price Index of %s: %d providers, %s, rate %s USD per euro.",
            generated or "an unknown day",
            len(servers),
            context[0],
            context[2],
        )
        left_out = [name for name in servers if name not in config.providers]
        if left_out:
            self.logger.info("The index's providers not crawled are left out: %s.", ", ".join(sorted(left_out)))
        exclude = re.compile(config.exclude) if config.exclude else None
        prices: List[ReferencePrice] = []
        for name, listed in servers.items():
            provider = config.providers.get(name)
            if provider is None:
                self.logger.debug("The index's %s servers are left out: not a provider of the project.", name)
                continue
            region = config.region_overrides.get(provider, regions.get(name, ""))
            if not region:
                self.logger.warning("The index gives no region for %s: its servers cannot match.", name)
            self.logger.debug("Reading the index's %s servers, compared in %s.", name, region)
            prices.extend(self._servers(listed, provider, region, context, exclude))
        self.logger.info(
            "%d EU Cloud Price Index servers read, priced on %s.", len(prices), generated or "an unknown day"
        )
        return prices
