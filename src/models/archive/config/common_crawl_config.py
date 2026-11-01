from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Dict, List, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.archive.exception import DuplicateArchiveEntryError, InvalidArchiveValueError
from models.cloud.enums import CloudProvider


class CommonCrawlConfig(BaseModel):
    """How Common Crawl, the second web archive, is read: its index, its WARC files and its politeness.

    Attributes:
        SECURE (ClassVar[Tuple[str, ...]]): The scheme every Common Crawl URL starts with.
        CRAWL_ID (ClassVar[re.Pattern[str]]): A crawl identifier, its year and week, e.g. `CC-MAIN-2024-10`.
        collinfo_url (str): The list of the crawls and of their URL index.
        data_url (str): The host of the WARC files, a capture read from its file by byte range.
        request_delay_ms (int): The wait between two requests to Common Crawl (it asks for low request rates).
        retry_wait_s (int): The wait before asking again after Common Crawl answered it is busy (HTTP 503 "Slow
            Down", or another 5xx).
        max_retries (int): How many times a busy answer is asked again.
        max_captures (int): The most captures listed for a target in one crawl.
        survey_per_year (int): The crawls of each year the survey looks up (the first ones), 0 for every crawl.
        backfill_per_year (int): The crawls of each year the backfill reads (the first ones), 0 for every crawl.
        providers (List[CloudProvider]): The providers whose targets are looked up in Common Crawl (those the
            Internet Archive barely holds).
        obey_robots (bool): Whether the `robots.txt` of Common Crawl's hosts is obeyed. Both the index host and the
            WARC host disallow every robot (but the crawl list), so Common Crawl is only read once it is set to
            false: the user's choice, as for the providers' price APIs.

    Notes:
        A crawl is a month or two of the web: its index answers one URL, or a URL prefix, with every capture of the
        crawl (its WARC file, offset and length). There are about 6 crawls a year since 2013, so the survey looks up
        only the first crawls of each year.
    """

    SECURE: ClassVar[Tuple[str, ...]] = ("https://",)
    CRAWL_ID: ClassVar[re.Pattern[str]] = re.compile(r"^CC-MAIN-(\d{4})-(\d{2})$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    collinfo_url: str = Field(
        default="https://index.commoncrawl.org/collinfo.json", min_length=10, description="The list of the crawls."
    )
    data_url: str = Field(default="https://data.commoncrawl.org/", min_length=10, description="The WARC host.")
    request_delay_ms: int = Field(default=4000, ge=1000, le=60000, description="The wait between two requests.")
    retry_wait_s: int = Field(default=60, ge=1, le=900, description="The wait before asking again.")
    max_retries: int = Field(default=5, ge=0, le=10, description="How many times a busy answer is asked again.")
    max_captures: int = Field(default=1000, ge=1, le=100000, description="The most captures of a target per crawl.")
    survey_per_year: int = Field(default=1, ge=0, le=12, description="The crawls of each year surveyed.")
    backfill_per_year: int = Field(default=0, ge=0, le=12, description="The crawls of each year backfilled.")
    providers: List[CloudProvider] = Field(default_factory=list, description="The providers looked up.")
    obey_robots: bool = Field(default=True, description="Whether the robots.txt of Common Crawl is obeyed.")

    @field_validator("collinfo_url", mode="before")
    def validate_collinfo_url(cls, value: JsonValue) -> JsonValue:
        """Validate the raw crawl list URL: an https URL.

        Args:
            value (JsonValue): The raw URL.

        Returns:
            JsonValue: The URL (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If it is not an https URL.
        """
        if isinstance(value, str) and not value.startswith(cls.SECURE):
            raise InvalidArchiveValueError("Common Crawl index URL", value, "an https URL")
        return value

    @field_validator("data_url", mode="before")
    def validate_data_url(cls, value: JsonValue) -> JsonValue:
        """Validate the raw WARC host: an https URL ending with a slash (the file names are appended to it).

        Args:
            value (JsonValue): The raw URL.

        Returns:
            JsonValue: The URL (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If it is not an https URL ending with a slash.
        """
        if isinstance(value, str) and not (value.startswith(cls.SECURE) and value.endswith("/")):
            raise InvalidArchiveValueError("Common Crawl data URL", value, "an https URL ending with a slash")
        return value

    @field_validator("providers", mode="before")
    def validate_providers(cls, value: JsonValue) -> JsonValue:
        """Validate the raw providers: each once.

        Args:
            value (JsonValue): The raw providers.

        Returns:
            JsonValue: The providers (checked by pydantic afterwards).

        Raises:
            DuplicateArchiveEntryError: If a provider is listed twice.
        """
        if isinstance(value, list):
            seen: List[str] = []
            for provider in value:
                if str(provider) in seen:
                    raise DuplicateArchiveEntryError("Common Crawl provider", str(provider))
                seen.append(str(provider))
        return value

    ############################
    # Publicly Exposed Methods #
    ############################

    def pick(self, crawls: List[str], per_year: int) -> List[str]:
        """Pick the crawls read: the first ones of each year, the oldest first.

        Args:
            crawls (List[str]): The crawl identifiers, in any order (those not named `CC-MAIN-YYYY-WW` left out).
            per_year (int): The crawls kept per year, 0 for every one.

        Returns:
            List[str]: The crawls kept, the oldest first.
        """
        dated = sorted(
            (found.group(1), found.group(2), crawl) for crawl in crawls if (found := self.CRAWL_ID.match(crawl))
        )
        kept: List[str] = []
        counts: Dict[str, int] = {}
        for year, _, crawl in dated:
            counts[year] = counts.get(year, 0) + 1
            if per_year == 0 or counts[year] <= per_year:
                kept.append(crawl)
        return kept
