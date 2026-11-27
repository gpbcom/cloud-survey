from __future__ import annotations

# Standard Library Imports.
import asyncio
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Tuple, Union
from urllib.parse import urljoin

# Third Party Imports.
from scrapling.spiders import Request, Response

# First Party Imports.
from crawler.cloud.aws.crawler import AWSCrawler
from crawler.cloud.aws.enums import AwsOfferField
from crawler.cloud.base import PriceFact
from crawler.exception import CatalogueFormatError, PriceDownloadError
from models.archive.survey.offer_version import OfferVersion
from models.cloud.enums import PriceSourceKind
from models.cloud.prices.facts.service_price import ServicePrice


class AwsArchivePriceCrawler(AWSCrawler):
    """Read one past version of an AWS offer, for some regions, from the AWS Price List archive.

    Attributes:
        REGION_INDEX (ClassVar[str]): The region index of a version, formatted with the offer and the version.
        QUEUE_SIZE (ClassVar[int]): The prices read ahead of the staging, all files together (the memory held).
        name (str): The crawler name.
        offer (str): The offer read, e.g. `AmazonEC2`.
        version (OfferVersion): The version read.
        regions (List[str]): The regions read, every region of the version when empty.
        done (Dict[str, int]): The price files already read, with the prices each gave (skipped).
        files_at_once (int): The region files downloaded at the same time.
        share (int): The rank of the share of the regions read, from 0.
        shares (int): The shares the regions are split into: this crawler reads every `shares`-th region from
            `share` (several worker processes read a version together).

    Notes:
        - It is the AWS crawler, its CSV reading untouched, pointed at a version instead of the current one: the
          prices have the keys (`RateCode`) and fields of the live crawl, so the history and the live prices chain.
        - Each price is marked `list-version`, its source the versioned CSV file (recorded as a price source with
          the version, which is also how an interrupted backfill resumes).
        - The free tiers and the savings plans are not read: the archive has no past free tiers, and the savings
          plans start in 2019.
        - When every region is read by this crawler alone and none failed, the region index itself is recorded as a
          price source: the whole version is read, and a later backfill skips it without asking for it again. When
          the regions are shared out, the backfill records it once every share is read.
        - Its region files are read `files_at_once` at a time (the price stream lock lets that many through), their
          prices mixed as they come through a bounded queue: a file read ahead waits while the staging catches up.
    """

    QUEUE_SIZE: ClassVar[int] = 20000
    REGION_INDEX: ClassVar[str] = "/offers/v1.0/aws/{offer}/{version}/region_index.json"
    name = "aws-archive-prices"

    def __init__(
        self,
        offer: str,
        version: OfferVersion,
        regions: List[str],
        done: Optional[Dict[str, int]] = None,
        crawldir: Optional[Union[str, Path]] = None,
        interval: float = 300.0,
        files_at_once: int = 1,
        share: int = 0,
        shares: int = 1,
    ) -> None:
        """Initialize the crawler.

        Args:
            offer (str): The offer read.
            version (OfferVersion): The version read.
            regions (List[str]): The regions read, every region of the version when empty.
            done (Optional[Dict[str, int]]): The price files already read, with the prices each gave (skipped).
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
            files_at_once (int): The region files downloaded at the same time.
            share (int): The rank of the share of the regions read, from 0.
            shares (int): The shares the regions are split into.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.offer = offer
        self.version = version
        self.regions = regions
        self.done = done if done is not None else {}
        self.files_at_once = max(files_at_once, 1)
        self.price_stream_lock = asyncio.Semaphore(self.files_at_once)
        self.shares = max(shares, 1)
        self.share = min(max(share, 0), self.shares - 1)

    ############################
    # Internal Helpers Methods #
    ############################

    def _archived(self, fact: ServicePrice) -> ServicePrice:
        """Mark a price as read from a past price list version.

        Args:
            fact (ServicePrice): The price, as the live crawl reads it.

        Returns:
            ServicePrice: The same price, its source kind `list-version`.
        """
        return fact.model_copy(update={"source_kind": PriceSourceKind.LIST_VERSION})

    async def _price_requests(self) -> AsyncGenerator[Request]:
        """Request the region index of the version.

        Yields:
            AsyncGenerator[Request]: The region index request.
        """
        url = urljoin(self.PRICE_HOST, self.REGION_INDEX.format(offer=self.offer, version=self.version.version))
        self.logger.info("Reading the AWS %s version %s (%s).", self.offer, self.version.version, self.version.begins)
        yield self._price_request(url, {self.PRICE_OFFER: self.offer})

    async def _read_file(
        self, region: str, url: str, queue: asyncio.Queue[Optional[ServicePrice]], counts: Dict[str, int]
    ) -> None:
        """Read one region file of the version into the queue, then put the end mark (`None`), whatever happens.

        Args:
            region (str): The region of the file.
            url (str): The file.
            queue (asyncio.Queue[Optional[ServicePrice]]): Where its prices go, marked as a past price list version.
            counts (Dict[str, int]): The prices of each file read whole (completed with this one's).
        """
        rows = 0
        try:
            async for fact in self._file_prices(url, self.offer, region, url):
                rows += 1
                await queue.put(self._archived(fact))
        except PriceDownloadError as e:
            self.logger.error("The AWS %s version file %s is not read whole: %s", self.offer, url, e)
            self.price_failures.add(url)
        else:
            self._record_price_source(url, rows, version=self.version.version)
            counts[url] = rows
            self.logger.info("AWS %s %s of %s read: %d prices.", self.offer, region, self.version.begins, rows)
        finally:
            await queue.put(None)

    async def _extract_prices(self, response: Response) -> AsyncGenerator[PriceFact]:
        """Stream the prices of the version's files of the regions read.

        Args:
            response (Response): The region index of the version.

        Yields:
            AsyncGenerator[PriceFact]: The prices of each region file, marked as a past price list version.

        Raises:
            CatalogueFormatError: If the region index is not a JSON object.
        """
        data = self._json_body(response)
        if not isinstance(data, dict):
            self.logger.error("The AWS region index %s is not an object.", response.url)
            raise CatalogueFormatError(self.name, response.url, "the region index is not a JSON object")
        regions = self._as_object(data.get(AwsOfferField.REGIONS))
        files: List[Tuple[str, str]] = []
        for region in (self.regions or sorted(regions))[self.share :: self.shares]:
            path = self._as_text(self._as_object(regions.get(region)).get(AwsOfferField.CURRENT_VERSION_URL))
            if not path:
                self.logger.info("The AWS %s version %s has no %s file.", self.offer, self.version.version, region)
                continue
            url = urljoin(self.PRICE_HOST, path.replace(self.JSON_FILE, self.CSV_FILE))
            if url in self.done:
                self.logger.debug("The AWS %s version file %s is already read.", self.offer, url)
                continue
            files.append((region, url))
        queue: asyncio.Queue[Optional[ServicePrice]] = asyncio.Queue(maxsize=self.QUEUE_SIZE)
        counts: Dict[str, int] = {}
        tasks = [asyncio.create_task(self._read_file(region, url, queue, counts)) for region, url in files]
        try:
            left = len(tasks)
            while left:
                fact = await queue.get()
                if fact is None:
                    left -= 1
                    continue
                yield fact
            for task in tasks:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
        total = sum(counts.values())
        if not self.regions and self.shares == 1 and not self.price_failures:
            self._record_price_source(str(response.url), total, version=self.version.version)
            self.logger.info("The AWS %s version %s is read whole.", self.offer, self.version.version)
