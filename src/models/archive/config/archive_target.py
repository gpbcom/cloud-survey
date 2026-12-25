from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from typing import ClassVar, List, Optional, Tuple

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationInfo, field_validator

# First Party Imports.
from models.archive.enums import ArchiveKind, ArchiveMatch, ArchiveParser
from models.archive.exception import InvalidArchiveValueError


class ArchiveTarget(BaseModel):
    """A price URL, or URL prefix, of a provider whose captures are looked up in the Internet Archive.

    Attributes:
        SCHEMES (ClassVar[Tuple[str, ...]]): The schemes a target must not carry (the archive matches both).
        url (str): The URL without its scheme, e.g. `aws.amazon.com/ec2/pricing/`.
        match (ArchiveMatch): Whether the URL alone or every URL starting with it is looked up.
        kind (ArchiveKind): What the target holds.
        contains (Optional[str]): For a prefix target, only the URLs containing this text (lower case), e.g.
            `price` to find the pricing pages of a whole site.
        service (Optional[str]): The service a page prices, the name of its backfilled prices (its URL when `None`).
        parser (ArchiveParser): How its captures are read back into prices.
        until (Optional[date]): The last day its captures are read for, and its backfilled prices end (a file frozen
            after it, or replaced by an official archive), `None` for every capture.
        whole (bool): For a `source` target, whether one capture of it lists every price of its services and regions:
            the archived rows a complete capture no longer lists then end at its day (delisted).
        exclude (List[str]): For a prefix target, the regular expressions (lower case) of the page keys never read
            among those listed (lower-case URL without scheme nor `www.`, e.g. `/price/product/js/`): pages
            that hold no price, or another page's prices.

    Notes:
        A `source` target may name the URL of a `page` target: the page is then read twice, once by the page
        reader and once by the live crawler's own reader, so its key carries the kind (`#source`).
    """

    SCHEMES: ClassVar[Tuple[str, ...]] = ("http://", "https://")

    model_config = ConfigDict(frozen=True, extra="forbid")

    url: str = Field(min_length=4, max_length=500, description="The URL without its scheme.")
    match: ArchiveMatch = Field(default=ArchiveMatch.EXACT, description="How the URL is looked up.")
    kind: ArchiveKind = Field(default=ArchiveKind.PAGE, description="What the target holds.")
    until: Optional[date] = Field(default=None, description="The last day its captures are read for.")
    parser: ArchiveParser = Field(default=ArchiveParser.PAGE, description="How its captures are read.")
    service: Optional[str] = Field(default=None, min_length=2, max_length=120, description="The service priced.")
    contains: Optional[str] = Field(default=None, min_length=2, max_length=60, description="The text the URLs contain.")
    whole: bool = Field(default=False, description="Whether one capture lists every price of its services.")
    exclude: List[str] = Field(default_factory=list, description="The patterns of the page keys never read.")

    @field_validator("url", mode="before")
    def validate_url(cls, value: JsonValue) -> JsonValue:
        """Validate the raw URL: no scheme, no space.

        Args:
            value (JsonValue): The raw URL.

        Returns:
            JsonValue: The URL (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If it carries a scheme or a space.
        """
        if isinstance(value, str) and (value.startswith(cls.SCHEMES) or any(char.isspace() for char in value)):
            raise InvalidArchiveValueError("archived URL", value, "a URL without scheme nor space")
        return value

    @field_validator("contains", mode="before")
    def validate_contains(cls, value: JsonValue) -> JsonValue:
        """Validate the raw text the URLs must contain: lower-case letters, digits and hyphens.

        Args:
            value (JsonValue): The raw text.

        Returns:
            JsonValue: The text (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If it holds other characters (it becomes a regular expression).
        """
        if isinstance(value, str) and not all(char.islower() or char.isdigit() or char == "-" for char in value):
            raise InvalidArchiveValueError("URL filter", value, "lower-case letters, digits and hyphens")
        return value

    @field_validator("whole", mode="before")
    def validate_whole(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw completeness flag: only a `source` target lists every price of its services.

        Args:
            value (JsonValue): The raw flag.
            info (ValidationInfo): The fields validated before it (the kind).

        Returns:
            JsonValue: The flag (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If a target of another kind is flagged complete.
        """
        if value is True and info.data.get("kind") not in (None, ArchiveKind.SOURCE):
            raise InvalidArchiveValueError("completeness flag", str(value), "a `source` target")
        return value

    @field_validator("exclude", mode="before")
    def validate_exclude(cls, value: JsonValue, info: ValidationInfo) -> JsonValue:
        """Validate the raw patterns of the excluded pages: lower-case regular expressions of a prefix target.

        Args:
            value (JsonValue): The raw patterns.
            info (ValidationInfo): The fields validated before them (the match).

        Returns:
            JsonValue: The patterns (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If an exact target excludes pages, or a pattern is not a lower-case regular
                expression (the page keys are lower case: an upper-case letter would never match).
        """
        if isinstance(value, list) and value and info.data.get("match") is ArchiveMatch.EXACT:
            raise InvalidArchiveValueError("page exclusion", str(value), "a `prefix` target")
        for pattern in value if isinstance(value, list) else []:
            if isinstance(pattern, str) and pattern != pattern.lower():
                raise InvalidArchiveValueError("page key pattern", pattern, "a lower-case pattern")
            try:
                re.compile(str(pattern))
            except re.error as e:
                raise InvalidArchiveValueError("page key pattern", str(pattern), "a regular expression") from e
        return value

    ############################
    # Publicly Exposed Methods #
    ############################

    def excluded(self, page: str) -> bool:
        """Tell whether a page listed under the target is never read.

        Args:
            page (str): The page key (lower-case URL without scheme nor `www.`).

        Returns:
            bool: Whether one of the `exclude` patterns finds it.
        """
        return any(re.search(pattern, page) for pattern in self.exclude)

    def key(self) -> str:
        """Name the target.

        Returns:
            str: `match:url`, with `~contains` when the URLs are filtered, and `#source` for a `source` target.
        """
        suffix = f"#{self.kind.value}" if self.kind is ArchiveKind.SOURCE else ""
        return f"{self.match.value}:{self.url}" + (f"~{self.contains}" if self.contains else "") + suffix
