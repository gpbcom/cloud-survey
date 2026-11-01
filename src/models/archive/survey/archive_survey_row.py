from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.archive.enums import ArchiveKind, ArchiveMatch, ArchiveName
from models.archive.exception import InvalidArchiveValueError
from models.cloud.enums import CloudProvider


class ArchiveSurveyRow(BaseModel):
    """What a web archive holds of one price target of a provider.

    Attributes:
        FIRST_YEAR (ClassVar[int]): The earliest plausible capture year.
        LAST_YEAR (ClassVar[int]): The latest plausible capture year.
        provider (CloudProvider): The provider.
        url (str): The target URL, without scheme.
        match (ArchiveMatch): Whether the URL alone or every URL starting with it was looked up.
        kind (ArchiveKind): What the target holds.
        contains (Optional[str]): The text the URLs of a prefix target had to contain, `None` without filter.
        captures (int): The months with a successful capture (exact target), or the distinct URLs captured (prefix
            target).
        first (Optional[date]): The day of the earliest successful capture, `None` without any.
        last (Optional[date]): The day of the latest successful capture (exact target), `None` without any or for a
            prefix target.
        truncated (bool): Whether the prefix listing stopped at the configured maximum.
        sample (List[str]): A few captured URLs of a prefix target, the earliest first.
        archive (ArchiveName): The archive surveyed, the Internet Archive for the rows written before Common Crawl
            was surveyed too.
        years (List[int]): The years with a successful capture (exact target), or the years the URLs were first
            captured (prefix target), in order.
    """

    FIRST_YEAR: ClassVar[int] = 1990
    LAST_YEAR: ClassVar[int] = 2100

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider.")
    url: str = Field(min_length=1, max_length=500, description="The target URL, without scheme.")
    match: ArchiveMatch = Field(description="How the URL was looked up.")
    kind: ArchiveKind = Field(description="What the target holds.")
    contains: Optional[str] = Field(default=None, max_length=60, description="The text the URLs had to contain.")
    captures: int = Field(default=0, ge=0, description="The months captured, or the URLs captured.")
    first: Optional[date] = Field(default=None, description="The earliest successful capture.")
    last: Optional[date] = Field(default=None, description="The latest successful capture.")
    truncated: bool = Field(default=False, description="Whether the prefix listing was cut.")
    sample: List[str] = Field(default_factory=list, description="A few captured URLs of a prefix target.")
    archive: ArchiveName = Field(default=ArchiveName.WAYBACK, description="The archive surveyed.")
    years: List[int] = Field(default_factory=list, description="The years captured.")

    @field_validator("years", mode="before")
    def validate_years(cls, value: JsonValue) -> JsonValue:
        """Validate the raw years: plausible years of the web, each once, in order.

        Args:
            value (JsonValue): The raw years.

        Returns:
            JsonValue: The years (checked by pydantic afterwards).

        Raises:
            InvalidArchiveValueError: If a year is not between 1990 and 2100, or the years are not sorted and unique.
        """
        if isinstance(value, list):
            years = [year for year in value if isinstance(year, int) and cls.FIRST_YEAR <= year <= cls.LAST_YEAR]
            if len(years) != len(value):
                raise InvalidArchiveValueError("capture years", str(value), "years between 1990 and 2100")
            if years != sorted(set(years)):
                raise InvalidArchiveValueError("capture years", str(value), "sorted years, each once")
        return value
