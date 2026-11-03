from __future__ import annotations

# Standard Library Imports.
import re
from decimal import Decimal
from logging import Logger, getLogger
from typing import Callable, ClassVar, Dict, List, Optional, Tuple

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


class VantageSource(BaseReferenceSource):
    """The instance lists of Vantage (ec2instances.info) for Azure and Google: on-demand Linux prices by region.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        SPACES (ClassVar[re.Pattern[str]]): The spaces of an Azure region's display name.
        AZURE (ClassVar[str]): The name of the Azure list in the configuration.
        GCP (ClassVar[str]): The name of the Google list in the configuration.

    Notes:
        - Azure: a machine is named like `d2sv5`, a region by a slug whose display name, without spaces and
          lower-cased, is the stored region code (`Germany West Central` is `germanywestcentral`).
        - Google: a machine type and its region codes are the stored ones, with its virtual CPUs and memory, so the
          machine is compared with its family's stored core and memory prices. Machines with GPUs are left out (the
          GPU is priced apart).
        - The prices are US dollars per hour.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.VANTAGE
    SPACES: ClassVar[re.Pattern[str]] = re.compile(r"\s+")
    AZURE: ClassVar[str] = "azure"
    GCP: ClassVar[str] = "gcp"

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

    def _on_demand(self, pricing: JsonValue, region: str) -> JsonValue:
        """Read the Linux on-demand price of a machine in a region.

        Args:
            pricing (JsonValue): The machine's prices by region and system.
            region (str): The region's key in them.

        Returns:
            JsonValue: The price as written, `None` when there is none.
        """
        regional = pricing.get(region) if isinstance(pricing, dict) else None
        linux = regional.get("linux") if isinstance(regional, dict) else None
        return linux.get("ondemand") if isinstance(linux, dict) else None

    def _azure(
        self, machine: Dict[str, JsonValue], config: ReferenceSourceConfig, provider: CloudProvider
    ) -> List[ReferencePrice]:
        """Read the prices of an Azure machine in the regions configured.

        Args:
            machine (Dict[str, JsonValue]): The machine.
            config (ReferenceSourceConfig): The source (the regions read).
            provider (CloudProvider): The provider.

        Returns:
            List[ReferencePrice]: Its prices.
        """
        names = machine.get("regions")
        pricing = machine.get("pricing")
        if not isinstance(names, dict) or not isinstance(pricing, dict):
            self.logger.debug("The Azure machine %s has no regions or prices.", machine.get("instance_type"))
            return []
        prices: List[ReferencePrice] = []
        for slug in pricing:
            region = self.SPACES.sub("", str(names.get(slug) or slug)).lower()
            if config.regions and region not in config.regions:
                continue
            price = self._reference(
                provider,
                str(machine.get("instance_type") or ""),
                region,
                PriceUnit.HOUR,
                self._on_demand(pricing, slug),
                "USD",
            )
            if price is not None:
                prices.append(price)
        return prices

    def _gcp(
        self, machine: Dict[str, JsonValue], config: ReferenceSourceConfig, provider: CloudProvider
    ) -> List[ReferencePrice]:
        """Read the prices of a Google machine type in the regions configured.

        Args:
            machine (Dict[str, JsonValue]): The machine type.
            config (ReferenceSourceConfig): The source (the regions read).
            provider (CloudProvider): The provider.

        Returns:
            List[ReferencePrice]: Its prices, none for a machine with GPUs.
        """
        pricing = machine.get("pricing")
        gpus = self._decimal(machine.get("GPU") or 0) or Decimal(0)
        if not isinstance(pricing, dict) or gpus > 0:
            self.logger.debug(
                "The Google machine %s is left out (%s).",
                machine.get("instance_type"),
                "GPU" if gpus > 0 else "no prices",
            )
            return []
        vcpu, memory = self._decimal(machine.get("vCPU")), self._decimal(machine.get("memory"))
        prices: List[ReferencePrice] = []
        for region in pricing:
            if config.regions and region not in config.regions:
                continue
            price = self._reference(
                provider,
                str(machine.get("instance_type") or ""),
                region,
                PriceUnit.HOUR,
                self._on_demand(pricing, region),
                "USD",
                (None, vcpu, memory, None),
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
        """Read the Azure and Google lists.

        Args:
            config (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): Unused (every machine of the regions configured is read).
            key (Optional[str]): Unused (the lists need no key).

        Returns:
            List[ReferencePrice]: The prices.

        Raises:
            BenchmarkSourceError: If a list cannot be read, or is not a list of machines.
        """
        prices: List[ReferencePrice] = []
        for name, url in config.urls.items():
            provider = self._provider(config, name)
            reader: Callable[[Dict[str, JsonValue], ReferenceSourceConfig, CloudProvider], List[ReferencePrice]]
            match name:
                case self.AZURE:
                    self.logger.info("The Vantage %s list is read as Azure machines for %s.", name, provider.value)
                    reader = self._azure
                case self.GCP:
                    self.logger.info(
                        "The Vantage %s list is read as Google machine types for %s.", name, provider.value
                    )
                    reader = self._gcp
                case _:
                    self.logger.info("The Vantage %s list has no reader.", name)
                    self.logger.warning("The Vantage list %r has no reader: it is left out.", name)
                    continue
            machines = await self.fetcher.json(url)
            if not isinstance(machines, list):
                self.logger.error("The Vantage %s list is not a list of machines.", name)
                raise BenchmarkSourceError(self.SOURCE.value, f"the {name} list is not a list of machines")
            before = len(prices)
            malformed = 0
            self.logger.debug("Reading %d Vantage %s machines.", len(machines), name)
            for machine in machines:
                if not isinstance(machine, dict):
                    malformed += 1
                    continue
                prices.extend(reader(machine, config, provider))
            if malformed:
                self.logger.warning("%d Vantage %s entries are not machines and left out.", malformed, name)
            if len(prices) == before:
                self.logger.warning("No Vantage %s price was read in the regions configured.", name)
            self.logger.info("%d Vantage %s prices read from %d machines.", len(prices) - before, name, len(machines))
        return prices
