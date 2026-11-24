from __future__ import annotations

# Standard Library Imports.
import re
from datetime import date
from typing import ClassVar, Optional, Pattern

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import MarketPlayer
from models.stats.exception import InvalidHostMappingError


class HostMapping(BaseModel):
    """The player behind a name-server domain of the Webhosting.info tables.

    Attributes:
        HOST (ClassVar[Pattern[str]]): The format of a name-server domain, as the tables print it.
        host (str): The name-server domain, e.g. `OVH.NET`.
        player (MarketPlayer): The player owning it, from `since` when it was acquired.
        since (Optional[date]): When the player acquired it, `None` when it always owned it.
        before (Optional[MarketPlayer]): The player of the domain before `since`.
    """

    HOST: ClassVar[Pattern[str]] = re.compile(r"^[A-Z0-9][A-Z0-9.-]*\.[A-Z]{2,}$")

    model_config = ConfigDict(frozen=True, extra="forbid")

    host: str = Field(description="The name-server domain.")
    player: MarketPlayer = Field(description="The player owning it.")
    since: Optional[date] = Field(default=None, description="When the player acquired it.")
    before: Optional[MarketPlayer] = Field(default=None, description="The player of the domain before `since`.")

    @field_validator("host", mode="before")
    def validate_host(cls, value: JsonValue) -> JsonValue:
        """Validate the raw name-server domain: upper case, as the tables print it.

        Args:
            value (JsonValue): The raw domain.

        Returns:
            JsonValue: The domain.

        Raises:
            InvalidHostMappingError: If it is not an upper-case domain.
        """
        if not (isinstance(value, str) and cls.HOST.match(value)):
            raise InvalidHostMappingError(f"a host must be an upper-case domain, got {value!r}.")
        return value

    def player_on(self, day: date) -> MarketPlayer:
        """Get the player owning the domain on a day.

        Args:
            day (date): The day.

        Returns:
            MarketPlayer: `before` until the acquisition (a share is never credited to a later owner), else `player`.
        """
        if self.since is not None and self.before is not None and day < self.since:
            return self.before
        return self.player
