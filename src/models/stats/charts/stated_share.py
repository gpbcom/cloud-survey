from __future__ import annotations

# Standard Library Imports.
import re
from typing import ClassVar, Dict, Optional, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import MarketPlayer, MarketSegment
from models.stats.exception import InvalidChartSpecError


class StatedShare(BaseModel):
    """Figures a release states in words, in a wording its regular extraction does not read.

    Attributes:
        PERIOD (ClassVar[Pattern[str]]): The format of a quarter or a year.
        article (str): The slug of the article.
        quote (str): The words stating the figures, checked against the article at each crawl.
        period (str): The quarter or the year of the figures.
        segment (MarketSegment): The market of the figures.
        shares (Dict[MarketPlayer, float]): The share of each player, in percent.
        market_bn (Optional[float]): The market size stated, in billions.
        approximate (bool): Whether the figures are stated as approximations ("over 30%").
    """

    PERIOD: ClassVar[Pattern[str]] = re.compile(r"^\d{4}(Q[1-4])?$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    article: str = Field(min_length=1, description="The slug of the article.")
    quote: str = Field(min_length=1, description="The words stating the figures.")
    period: str = Field(description="The quarter or the year of the figures.")
    segment: MarketSegment = Field(default=MarketSegment.CLOUD_INFRASTRUCTURE, description="The market of the figures.")
    shares: Dict[MarketPlayer, float] = Field(default_factory=dict, description="The share of each player.")
    market_bn: Optional[float] = Field(default=None, gt=0, description="The market size stated.")
    approximate: bool = Field(default=False, description="Whether the figures are approximations.")

    @field_validator("period", mode="before")
    def validate_period(cls, value: JsonValue) -> JsonValue:
        """Validate the raw period: a quarter or a year.

        Args:
            value (JsonValue): The raw period.

        Returns:
            JsonValue: The period.

        Raises:
            InvalidChartSpecError: If it is not written `YYYY` or `YYYYQn`.
        """
        if not (isinstance(value, str) and cls.PERIOD.match(value)):
            raise InvalidChartSpecError(f"a period must be written YYYY or YYYYQn, got {value!r}.")
        return value

    @field_validator("shares", mode="before")
    def validate_shares(cls, value: JsonValue) -> JsonValue:
        """Validate the raw shares: each from 0 to 100.

        Args:
            value (JsonValue): The raw shares, by player.

        Returns:
            JsonValue: The shares.

        Raises:
            InvalidChartSpecError: If a share is not a number from 0 to 100.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidChartSpecError(f"the shares must be given per player, got {value!r}.")
        for share in value.values():
            if not (isinstance(share, (int, float)) and 0 <= share <= 100):
                raise InvalidChartSpecError(f"a share must be a number from 0 to 100, got {share!r}.")
        return value
