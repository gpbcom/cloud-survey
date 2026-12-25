from __future__ import annotations

# Standard Library Imports.
from typing import ClassVar, Dict, List, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.archive.config.archive_target import ArchiveTarget
from models.archive.config.common_crawl_config import CommonCrawlConfig
from models.archive.enums import ArchiveKind
from models.archive.exception import DuplicateArchiveEntryError, InvalidArchiveValueError
from models.cloud.enums import CloudProvider


class ArchiveConfig(BaseModel):
    """Where the past prices of each provider may be archived, read from `conf/prices/archive.yaml`.

    Attributes:
        NAMES (ClassVar[Dict[str, Tuple[str, str]]]): What each list of lower-case names holds, and the format of a
            name, for its errors.
        cdx_url (str): The capture index (CDX) API of the Internet Archive.
        request_delay_ms (int): The wait between two requests to the archive.
        retry_wait_s (int): The wait before asking again after the archive answered it is busy (HTTP 429 or 5xx).
        max_retries (int): How many times a busy answer is asked again.
        max_urls (int): The most distinct URLs listed for a prefix target.
        asset_extensions (List[str]): The file extensions (lower case, without dot) of the static assets a `page`
            prefix lists (scripts, styles, fonts, images, source maps): never holding prices, they are not read.
        sample (int): The URLs of a prefix target kept as examples in the survey.
        aws_offers_url (str): The offer index of the AWS Price List archive, whose offers list their versions.
        aws_key_offers (List[str]): The AWS offers shown one by one in the document (the others are summed up).
        aws_backfill_offers (List[str]): The AWS offers whose past versions are read into the price history, every
            offer of the survey when empty (the key offers first).
        aws_backfill_key_offers_only (bool): Whether, without `aws_backfill_offers`, only the key offers are read
            (the analyses read no other offer).
        aws_files_at_once (int): The region files of an AWS version downloaded at the same time, by each worker.
        aws_workers (int): The worker processes reading the region files of an AWS version together (each parses its
            share on a processor core of its own), 1 to read them in the backfill's own process.
        aws_request_delay_ms (int): The wait before each AWS archive file, in milliseconds (static files of
            Amazon's CDN: the Internet Archive's `request_delay_ms` does not apply).
        aws_backfill_regions (List[str]): The regions read of each of their versions, every region of each version
            when empty.
        aws_backfill_step_months (int): The months between two versions read (the first version of each step), 0
            to read every version.
        wayback_step_months (int): The months between two captures of a page read into the history (the first of
            each step), 0 to read every capture whose content changed, at most one a day.
        disk_path (str): A path on the disk of the database, whose free space is checked during a backfill.
        min_free_disk_gb (int): The free space below which a backfill stops (before the next version or page).
        legacy_regions (Dict[str, str]): The region codes of the region names of the former AWS price scripts.
        source_window_days (int): How far from the capture of a `source` target the capture of a page it leads to
            (the next page of an API, a file it names) may be, in days: a farther one leaves the capture incomplete.
        source_follow_ups (int): The most pages a capture of a `source` target leads to that are looked up.
        source_follow_wave (int): The pages of a capture looked up at once: a wave the archive has none of ends the
            capture (a source whose pages were never archived is not asked page by page).
        source_free_parameters (List[str]): The query parameters (lower case) a captured URL of a `source` prefix may
            carry with another value than the live crawler's request, or that the request lacks (pages, cache
            busters, API versions): a captured URL with any other differing parameter (another currency, another
            subsidiary) is not replayed.
        source_page_starts (Dict[str, List[str]]): The paging query parameters (lower case) and the values of the
            first page: a captured URL of a `source` prefix at another page (`$skip=3000`) starts no replay of its
            own, as the replay of the first page's capture reaches it.
        common_crawl (CommonCrawlConfig): How Common Crawl, the second archive, is read.
        providers (Dict[CloudProvider, List[ArchiveTarget]]): The targets of each provider.
    """

    NAMES: ClassVar[Dict[str, Tuple[str, str]]] = {
        "source_free_parameters": ("free query parameter", "a lower-case name"),
        "asset_extensions": ("asset extension", "a lower-case extension without dot"),
    }

    model_config = ConfigDict(frozen=True, extra="forbid")

    cdx_url: str = Field(
        default="https://web.archive.org/cdx/search/cdx", min_length=10, description="The capture index API."
    )
    request_delay_ms: int = Field(default=1500, ge=500, le=60000, description="The wait between two requests.")
    retry_wait_s: int = Field(default=45, ge=1, le=600, description="The wait before asking again.")
    max_retries: int = Field(default=4, ge=0, le=10, description="How many times a busy answer is asked again.")
    max_urls: int = Field(default=1000, ge=1, le=100000, description="The most URLs listed for a prefix.")
    asset_extensions: List[str] = Field(default_factory=list, description="The extensions of the assets never read.")
    sample: int = Field(default=10, ge=0, le=100, description="The URLs of a prefix kept as examples.")
    aws_offers_url: str = Field(
        default="https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/index.json",
        min_length=10,
        description="The offer index of the AWS Price List archive.",
    )
    aws_key_offers: List[str] = Field(default_factory=list, description="The AWS offers shown one by one.")
    aws_backfill_offers: List[str] = Field(default_factory=list, description="The AWS offers backfilled.")
    aws_backfill_key_offers_only: bool = Field(default=False, description="Whether only the key offers are read.")
    aws_files_at_once: int = Field(default=1, ge=1, le=16, description="The AWS files downloaded at once.")
    aws_workers: int = Field(default=1, ge=1, le=32, description="The processes reading an AWS version together.")
    aws_request_delay_ms: int = Field(default=1500, ge=100, le=60000, description="The wait before an AWS file.")
    aws_backfill_regions: List[str] = Field(default_factory=list, description="The regions backfilled.")
    aws_backfill_step_months: int = Field(default=0, ge=0, le=24, description="The months between two versions.")
    legacy_regions: Dict[str, str] = Field(default_factory=dict, description="The codes of the former regions.")
    wayback_step_months: int = Field(default=0, ge=0, le=24, description="The months between two captures.")
    disk_path: str = Field(default="/", min_length=1, description="A path on the disk of the database.")
    min_free_disk_gb: int = Field(default=60, ge=0, le=100000, description="The free space a backfill keeps.")
    source_window_days: int = Field(default=31, ge=0, le=366, description="How far a followed page may be.")
    source_follow_ups: int = Field(default=500, ge=0, le=100000, description="The most pages followed.")
    source_follow_wave: int = Field(default=10, ge=1, le=1000, description="The pages looked up at once.")
    source_free_parameters: List[str] = Field(
        default_factory=list, description="The query parameters a replayed URL may change."
    )
    source_page_starts: Dict[str, List[str]] = Field(
        default_factory=dict, description="The paging parameters and the values of the first page."
    )
    common_crawl: CommonCrawlConfig = Field(default_factory=CommonCrawlConfig, description="How Common Crawl is read.")
    providers: Dict[CloudProvider, List[ArchiveTarget]] = Field(
        default_factory=dict, description="The targets of each provider."
    )

    @field_validator("source_page_starts", mode="before")
    def validate_source_page_starts(cls, value: JsonValue) -> JsonValue:
        """Validate the raw paging parameters: lower-case names, each with a list of first-page values.

        Args:
            value (JsonValue): The raw parameters and their first-page values.

        Returns:
            JsonValue: The parameters (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If a name is not in lower case, or its values are not a list.
        """
        if isinstance(value, dict):
            for name, starts in value.items():
                if str(name) != str(name).lower():
                    raise InvalidArchiveValueError("paging query parameter", str(name), "a lower-case name")
                if not isinstance(starts, list):
                    raise InvalidArchiveValueError("first page values", repr(starts), "a list of values")
        return value

    @field_validator("source_free_parameters", "asset_extensions", mode="before")
    def validate_names(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate a raw list of names (free query parameters, asset extensions): lower case, no dot, each once.

        Args:
            value (JsonValue): The raw names.
            info (ValidationInfo): The field validated (what the names are, see `NAMES`).

        Returns:
            JsonValue: The names (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If a name is not in lower case or holds a dot.
            DuplicateArchiveEntryError: If a name is listed twice.
        """
        kind, expected = cls.NAMES[str(info.field_name)]
        if isinstance(value, list):
            seen: List[str] = []
            for name in value:
                if isinstance(name, str) and (name != name.lower() or "." in name):
                    raise InvalidArchiveValueError(kind, name, expected)
                if str(name) in seen:
                    raise DuplicateArchiveEntryError(kind, str(name))
                seen.append(str(name))
        return value

    @field_validator("providers", mode="before")
    def validate_providers(cls, value: JsonValue) -> JsonValue:
        """Validate the raw targets: each once per provider.

        Args:
            value (JsonValue): The raw targets of each provider.

        Returns:
            JsonValue: The targets (validated by their model afterwards).

        Raises:
            DuplicateArchiveEntryError: If a provider lists a target twice.
        """
        if isinstance(value, dict):
            for provider, targets in value.items():
                seen: List[str] = []
                for target in targets if isinstance(targets, list) else []:
                    if isinstance(target, dict):
                        contains = target.get("contains")
                        kind = target.get("kind")
                        key = (
                            f"{target.get('match', 'exact')}:{target.get('url')}"
                            + (f"~{contains}" if contains else "")
                            + (f"#{kind}" if kind == ArchiveKind.SOURCE.value else "")
                        )
                        if key in seen:
                            raise DuplicateArchiveEntryError(f"target of {provider}", key)
                        seen.append(key)
        return value

    ############################
    # Publicly Exposed Methods #
    ############################

    def targets(self) -> int:
        """Count the targets.

        Returns:
            int: The targets of every provider.
        """
        return sum(len(targets) for targets in self.providers.values())
