from __future__ import annotations

# Standard Library Imports.
import csv
from datetime import date
from logging import Logger, getLogger
from pathlib import Path
from typing import ClassVar, Dict, List, Optional, Tuple

# First Party Imports.
from analytics.pricing.benchmark.reference_fetcher import ReferenceFetcher
from analytics.pricing.benchmark.sources.base_reference_source import BaseReferenceSource
from analytics.pricing.exception import BenchmarkSourceError
from models.cloud.enums import CloudProvider, PriceUnit
from models.pricing.benchmark.config.reference_source_config import ReferenceSourceConfig
from models.pricing.benchmark.prices.reference_price import ReferencePrice
from models.pricing.enums import BenchmarkSource


class AwsPriceListSource(BaseReferenceSource):
    """The current AWS EC2 price list of some regions (the official per-region CSV files).

    Attributes:
        SOURCE (ClassVar[BenchmarkSource]): The source.
        HEADER (ClassVar[str]): The first column of the header row (the file starts with metadata lines).
        ENCODING (ClassVar[str]): The files' encoding.
        ESSENTIAL (ClassVar[Tuple[str, ...]]): The columns a file cannot lack (a condition of `require` on a column an
            older version lacks is not applied, with a warning).

    Notes:
        A region's file is about 170 MB: it is downloaded to the day's cache and read row by row, never loaded
        whole. The rows kept are those whose fields have the values of `require` (on-demand, shared tenancy, Linux,
        no pre-installed software, capacity used, `RunInstances`): one hourly price per instance type.
    """

    SOURCE: ClassVar[BenchmarkSource] = BenchmarkSource.AWS_PRICE_LIST
    HEADER: ClassVar[str] = "SKU"
    ENCODING: ClassVar[str] = "utf-8"
    ESSENTIAL: ClassVar[Tuple[str, ...]] = ("Instance Type", "PricePerUnit", "Currency")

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

    def _read(
        self, path: Path, region: str, config: ReferenceSourceConfig, provider: CloudProvider
    ) -> List[ReferencePrice]:
        """Read the on-demand Linux prices of a region's file.

        Args:
            path (Path): The file.
            region (str): Its region.
            config (ReferenceSourceConfig): The source (the values required).
            provider (CloudProvider): The provider.

        Returns:
            List[ReferencePrice]: One price per instance type.

        Raises:
            BenchmarkSourceError: If the file has no header row.
        """
        prices: Dict[str, ReferencePrice] = {}
        with path.open(encoding=self.ENCODING, newline="") as file:
            rows = csv.reader(file)
            header: Optional[List[str]] = None
            for row in rows:
                if row and row[0] == self.HEADER:
                    header = row
                    break
            if header is None:
                self.logger.error("The AWS price list of %s has no header row.", region)
                raise BenchmarkSourceError(self.SOURCE.value, f"the {region} price list has no header row")
            column = {name: index for index, name in enumerate(header)}
            self.logger.debug("The AWS price list of %s has %d columns.", region, len(header))
            missing = [name for name in self.ESSENTIAL if name not in column]
            if missing:
                self.logger.error("The AWS price list of %s lacks the columns %s.", region, ", ".join(missing))
                raise BenchmarkSourceError(self.SOURCE.value, f"the {region} price list lacks {', '.join(missing)}")
            require = {name: value for name, value in config.require.items() if name in column}
            if len(require) < len(config.require):
                self.logger.warning(
                    "The AWS price list of %s has no %s column (an older version): that condition is not applied.",
                    region,
                    ", ".join(name for name in config.require if name not in column),
                )
            scanned = short = duplicated = 0
            for row in rows:
                scanned += 1
                if len(row) < len(header):
                    short += 1
                    continue
                if any(row[column[name]] != value for name, value in require.items()):
                    continue
                item = row[column["Instance Type"]]
                effective = row[column["EffectiveDate"]] if "EffectiveDate" in column else ""
                price = self._reference(
                    provider,
                    item,
                    region,
                    PriceUnit.HOUR,
                    row[column["PricePerUnit"]],
                    row[column["Currency"]],
                    (None, None, None, date.fromisoformat(effective) if len(effective) == 10 else None),
                )
                if price is not None and item in prices:
                    duplicated += 1
                    self.logger.debug("A second %s price of %s in %s is left out.", region, item, row[0])
                elif price is not None:
                    prices[item] = price
            if short:
                self.logger.warning("%d rows of the AWS price list of %s are short and left out.", short, region)
            if duplicated:
                self.logger.warning(
                    "%d instance types of %s have several on-demand Linux rows: the first is kept.", duplicated, region
                )
            self.logger.debug("%d rows of the AWS price list of %s scanned.", scanned, region)
        self.logger.info("%d on-demand Linux prices read from the AWS price list of %s.", len(prices), region)
        return list(prices.values())

    ############################
    # Publicly Exposed Methods #
    ############################

    async def references(
        self, config: ReferenceSourceConfig, wanted: List[Tuple[str, str]], key: Optional[str]
    ) -> List[ReferencePrice]:
        """Read the on-demand Linux prices of the regions configured.

        Args:
            config (ReferenceSourceConfig): The source.
            wanted (List[Tuple[str, str]]): Unused (every instance type of the regions is read).
            key (Optional[str]): Unused (the files need no key).

        Returns:
            List[ReferencePrice]: The prices.

        Raises:
            BenchmarkSourceError: If a file cannot be downloaded or read.
        """
        provider = self._provider(config, "aws")
        template = self._url(config, "region")
        if not config.regions:
            self.logger.warning("No AWS region configured: the price list is not read.")
        prices: List[ReferencePrice] = []
        for region in config.regions:
            self.logger.info("Reading the AWS EC2 price list of %s.", region)
            path = await self.fetcher.download(template.format(region=region))
            try:
                prices.extend(self._read(path, region, config, provider))
            except (OSError, csv.Error, UnicodeDecodeError) as e:
                self.logger.error("The AWS price list of %s cannot be read: %s", region, e)
                raise BenchmarkSourceError(self.SOURCE.value, f"the {region} price list cannot be read ({e})") from e
        return prices
