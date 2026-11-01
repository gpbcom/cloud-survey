from __future__ import annotations

# Standard Library Imports.
from datetime import date
from pathlib import Path
from typing import AsyncGenerator, ClassVar, Dict, List, Optional, Union
from urllib.parse import urljoin

# Third Party Imports.
from pydantic import JsonValue, ValidationError
from scrapling.fetchers import FetcherSession
from scrapling.spiders import Request, Response
from scrapling.spiders.session import SessionManager

# First Party Imports.
from crawler.archive.aws_versions.enums import AwsIndexField, AwsVersionMeta
from crawler.cloud.base import BaseCloudCrawler
from crawler.tls.ca_bundle import CaBundle
from models.archive.config.archive_config import ArchiveConfig
from models.archive.survey.offer_version import OfferVersion
from models.archive.survey.offer_versions import OfferVersions


class AwsVersionSurveyCrawler(BaseCloudCrawler):
    """Survey the AWS Price List archive: how many versions of each offer AWS still serves, and since when.

    Attributes:
        DATE_LENGTH (ClassVar[int]): The characters of the day in an effective date (`YYYY-MM-DD`).
        name (str): The crawler name.
        catalogue_url (ClassVar[str]): The AWS price host.
        lazy_browser (ClassVar[bool]): The stealth browser is only started when a request uses it (never here).
        config (ArchiveConfig): Where the offer index is, and how politely it is read.
        offers (int): The offers surveyed so far.

    Notes:
        - The offer index (`/offers/v1.0/aws/index.json`) lists every offer with its version index, which lists every
          version with its effective dates and its own `index.json` (then `region_index.json` and per-region
          `index.csv`). AWS dates the oldest versions from December 2015.
        - It reads the indexes only, never a price file: that is the backfill's job.
        - One request at a time, `request_delay_ms` apart, `robots.txt` obeyed.
    """

    DATE_LENGTH: ClassVar[int] = 10
    name = "aws-versions-survey"
    catalogue_url: ClassVar[str] = "https://pricing.us-east-1.amazonaws.com/"
    lazy_browser: ClassVar[bool] = True

    def __init__(
        self, config: ArchiveConfig, crawldir: Optional[Union[str, Path]] = None, interval: float = 300.0
    ) -> None:
        """Initialize the crawler.

        Args:
            config (ArchiveConfig): Where the offer index is.
            crawldir (Optional[Union[str, Path]]): Directory for checkpoint files, enabling pause/resume.
            interval (float): Seconds between periodic checkpoint saves.
        """
        super().__init__(crawldir=crawldir, interval=interval)
        self.config = config
        self.download_delay = config.request_delay_ms / 1000
        self.offers = 0

    ############################
    # Internal Helpers Methods #
    ############################

    def _http_session_id(self) -> str:
        """Get the identifier of the HTTP session.

        Returns:
            str: The session identifier.
        """
        return f"{self.name}-http"

    def _request(self, url: str, meta: Dict[str, JsonValue]) -> Request:
        """Build a request of the HTTP session.

        Args:
            url (str): The index URL.
            meta (Dict[str, JsonValue]): The request meta.

        Returns:
            Request: The request.
        """
        headers = {"Accept": "application/json"}
        return Request(url, sid=self._http_session_id(), priority=self.PRIMARY_PRIORITY, meta=meta, headers=headers)

    def _day(self, value: JsonValue) -> Optional[date]:
        """Read the day of an effective date.

        Args:
            value (JsonValue): The date, e.g. `2015-12-01T00:00:00Z`.

        Returns:
            Optional[date]: The day, `None` when empty or malformed.
        """
        if not isinstance(value, str) or len(value) < self.DATE_LENGTH:
            return None
        try:
            return date.fromisoformat(value[: self.DATE_LENGTH])
        except ValueError:
            self.logger.debug("Malformed effective date %r ignored.", value)
            return None

    def _offer_requests(self, response: Response) -> List[Request]:
        """Request the version index of every offer of the offer index.

        Args:
            response (Response): The offer index.

        Returns:
            List[Request]: One request per offer.
        """
        offers = self._as_object(self._as_object(self._json_body(response)).get(AwsIndexField.OFFERS))
        requests: List[Request] = []
        for code, entry in offers.items():
            path = self._as_text(self._as_object(entry).get(AwsIndexField.VERSION_INDEX))
            if not path:
                self.logger.warning("The AWS offer %s has no version index: skipped.", code)
                continue
            requests.append(self._request(urljoin(response.url, path), {AwsVersionMeta.OFFER: code}))
        self.logger.info("%d AWS offers listed in the offer index.", len(requests))
        return requests

    def _versions(self, response: Response) -> Optional[OfferVersions]:
        """Summarize the version index of an offer.

        Args:
            response (Response): The version index.

        Returns:
            Optional[OfferVersions]: The summary, `None` when the offer code is invalid.
        """
        versions = self._as_object(self._as_object(self._json_body(response)).get(AwsIndexField.VERSIONS))
        history = sorted(
            (
                OfferVersion(version=code, begins=day)
                for code, entry in versions.items()
                if code.isdigit()
                and (day := self._day(self._as_object(entry).get(AwsIndexField.EFFECTIVE_BEGIN))) is not None
            ),
            key=lambda version: (version.begins, version.version),
        )
        try:
            return OfferVersions(
                offer=response.meta.get(AwsVersionMeta.OFFER),
                versions=len(versions),
                first=history[0].begins if history else None,
                last=history[-1].begins if history else None,
                history=history,
            )
        except ValidationError as e:
            self.logger.warning("Invalid version summary for %s: %s", response.url, e.errors()[0]["msg"])
            return None

    ############################
    # Publicly Exposed Methods #
    ############################

    def configure_sessions(self, manager: SessionManager) -> None:
        """Configure the HTTP session, the default one, and the stealth browser session, never started.

        Args:
            manager (SessionManager): Consistent scrapling session mechanism.
        """
        super().configure_sessions(manager)
        self.logger.debug("Configuring the HTTP session %s.", self._http_session_id())
        CaBundle(logger=self.logger).install()
        manager.add(
            self._http_session_id(),
            FetcherSession(
                impersonate="chrome",
                stealthy_headers=False,
                timeout=90,
                retries=self.fetch_retries,
                retry_delay=round(self.retry_delay),
            ),
            default=True,
        )

    async def on_start(self, resuming: bool = False) -> None:
        """Count the offers from zero, unless the crawl is resumed.

        Args:
            resuming (bool): Whether the crawl is resumed from a checkpoint.
        """
        await super().on_start(resuming=resuming)
        if not resuming:
            self.offers = 0
        self.logger.debug("AWS price archive survey started (resuming: %s, %d offers so far).", resuming, self.offers)

    async def on_close(self) -> None:
        """Log the survey summary."""
        await super().on_close()
        self.logger.info("The AWS price archive survey is over: %d offers.", self.offers)

    async def start_requests(self) -> AsyncGenerator[Request]:
        """Request the offer index.

        Yields:
            AsyncGenerator[Request]: The offer index request.
        """
        self.logger.debug("Reading the AWS offer index %s.", self.config.aws_offers_url)
        yield self._request(self.config.aws_offers_url, {AwsVersionMeta.STAGE: AwsVersionMeta.OFFER_INDEX.value})

    async def parse(self, response: Response) -> AsyncGenerator[Union[Dict[str, JsonValue], Request]]:
        """Follow the offer index, or summarize a version index.

        Args:
            response (Response): The offer index or a version index.

        Yields:
            AsyncGenerator[Union[Dict[str, JsonValue], Request]]: The version index requests, or an offer
                summary as a dictionary.
        """
        if response.status != 200:
            self.logger.warning("AWS answered %s for %s: skipped.", response.status, response.url)
            return
        if response.meta.get(AwsVersionMeta.STAGE) == AwsVersionMeta.OFFER_INDEX.value:
            for request in self._offer_requests(response):
                yield request
            return
        summary = self._versions(response)
        if summary is None:
            return
        self.offers += 1
        self.logger.debug("AWS offer %s: %d versions from %s.", summary.offer, summary.versions, summary.first)
        yield summary.model_dump(mode="json")
