from __future__ import annotations

# Standard Library Imports.
from datetime import date
from decimal import Decimal, InvalidOperation
from logging import Logger, getLogger
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from pydantic import JsonValue, ValidationError

# First Party Imports.
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.enums import BenchmarkSource


class BaseReferenceSource:
    """An outside price source: reads its prices of the items the project stores.

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        fetcher (ReferenceFetcher): Downloads its files and answers.
        skipped (int): Its rows left out because a field is malformed.
        logger (Logger): The source logger.

    Notes:
        A source reads its on-demand Linux prices only, each in its unit (hour or month) and currency, in the
        provider's stored region code.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.LITERATURE

    def __init__(self, fetcher: ReferenceFetcher, logger: Optional[Logger] = None) -> None:
        """Initialize the source.

        Args:
            fetcher (ReferenceFetcher): Downloads its files and answers.
            logger (Optional[Logger]): The source logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.fetcher = fetcher
        self.skipped = 0
        self.logger.debug("Price source %s ready.", self.SOURCE.value)

    ############################
    # Internal Helpers Methods #
    ############################

    def _decimal(self, value: JsonValue) -> Optional[Decimal]:
        """Read a price written as a number or a string.

        Args:
            value (JsonValue): The raw price.

        Returns:
            Optional[Decimal]: The price, `None` when it is missing or not a number.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return None
        try:
            return Decimal(str(value).strip())
        except InvalidOperation:
            self.logger.debug("The %s value %r is not a number.", self.SOURCE.value, value)
            return None

    def _reference(
        self,
        provider: CloudProvider,
        item: str,
        region: str,
        unit: PriceUnit,
        price: JsonValue,
        currency: str,
        extras: Tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal], Optional[date]] = (None,) * 4,
    ) -> Optional[ReferencePrice]:
        """Build an outside price, leaving out a row with a malformed field.

        Args:
            provider (CloudProvider): The provider priced.
            item (str): The item as the source names it.
            region (str): The stored region code.
            unit (PriceUnit): Per hour or per month.
            price (JsonValue): The raw price.
            currency (str): Its currency.
            extras (Tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal], Optional[date]]): The exchange
                rate the source used, the virtual CPUs, the memory and the day it applies from.

        Returns:
            Optional[ReferencePrice]: The price, `None` when it is malformed, zero or missing (counted). A size that is
                not positive is left unknown (the price is kept, it only cannot be rebuilt from components).
        """
        amount = self._decimal(price)
        rate, vcpu, memory, effective = extras
        if (vcpu is not None and vcpu <= 0) or (memory is not None and memory <= 0):
            self.logger.debug(
                "The %s size of %s is unknown (%s vCPU, %s GiB): kept without it.",
                self.SOURCE.value,
                item,
                vcpu,
                memory,
            )
            vcpu, memory = None, None
        try:
            return ReferencePrice(
                source=self.SOURCE,
                provider=provider,
                item=item,
                region=region,
                unit=unit,
                price=amount if amount is not None else Decimal(0),
                currency=currency,
                usd_per_unit=rate,
                vcpu=vcpu,
                memory_gib=memory,
                effective=effective,
            )
        except ValidationError as e:
            self.skipped += 1
            self.logger.debug("A %s price of %s is left out: %s", self.SOURCE.value, item, e.errors()[0]["msg"])
            return None

    def _provider(self, config: ReferenceSourceConfig, name: str) -> CloudProvider:
        """Get the provider a source names.

        Args:
            config (ReferenceSourceConfig): The source.
            name (str): The source's name of the provider.

        Returns:
            CloudProvider: The provider.

        Raises:
            BenchmarkSourceError: If the configuration does not map the name to a provider.
        """
        provider = config.providers.get(name)
        if provider is None:
            self.logger.error("The %s configuration maps no provider to %r.", self.SOURCE.value, name)
            raise BenchmarkSourceError(self.SOURCE.value, f"no provider is mapped to {name!r}")
        return provider

    def _url(self, config: ReferenceSourceConfig, name: str) -> str:
        """Get a file or endpoint of a source.

        Args:
            config (ReferenceSourceConfig): The source.
            name (str): The file's name in the configuration.

        Returns:
            str: Its URL.

        Raises:
            BenchmarkSourceError: If the configuration has no such file.
        """
        url = config.urls.get(name)
        if url is None:
            self.logger.error("The %s configuration has no %r URL.", self.SOURCE.value, name)
            raise BenchmarkSourceError(self.SOURCE.value, f"the {name!r} URL is not configured")
        return url

    ############################
    # Publicly Exposed Methods #
    ############################

    async def references(
        self, config: ReferenceSourceConfig, wanted: List[Tuple[str, str]], key: Optional[str]
    ) -> List[ReferencePrice]:
        """Read the source's prices.

        Args:
            config (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): The stored items and regions asked, for a source priced item by item.
            key (Optional[str]): Its API key, when it needs one.

        Returns:
            List[ReferencePrice]: Its prices.

        Raises:
            BenchmarkSourceError: If it cannot be read or understood.
        """
        self.logger.error("The %s source reads no price: its class does not override `references`.", self.SOURCE.value)
        raise BenchmarkSourceError(self.SOURCE.value, "the source reads no price")
