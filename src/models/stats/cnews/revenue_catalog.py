from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

# First Party Imports.
from models.cloud.enums import MarketPlayer
from models.stats.cnews.revenue_edition import RevenueEdition
from models.stats.exception import InvalidRevenueEditionError


class RevenueCatalog(BaseModel):
    """What the CNews crawler reads.

    Attributes:
        editions (List[RevenueEdition]): The ranking tables, the oldest first.
        names (Dict[str, MarketPlayer]): The player of each name the tables print, lower case, the longest first.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    editions: List[RevenueEdition] = Field(default_factory=list, description="The ranking tables, the oldest first.")
    names: Dict[str, MarketPlayer] = Field(default_factory=dict, description="The player of each printed name.")

    @field_validator("names", mode="before")
    def validate_names(cls, value: JsonValue) -> JsonValue:
        """Validate the raw names: lower case, as they are compared.

        Args:
            value (JsonValue): The raw names, with their player.

        Returns:
            JsonValue: The names.

        Raises:
            InvalidRevenueEditionError: If a name is not in lower case.
        """
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise InvalidRevenueEditionError(f"the names must map to a player, got {value!r}.")
        for name in value:
            if name != name.casefold():
                raise InvalidRevenueEditionError(f"a name must be written in lower case, got {name!r}.")
        return value

    def player_of(self, name: str) -> Optional[MarketPlayer]:
        """Get the player of a name printed in a table.

        Args:
            name (str): The name, its footnote marks included.

        Returns:
            Optional[MarketPlayer]: Its player, `None` for a company which is not followed.
        """
        words = name.casefold()
        return next((player for known, player in self.names.items() if words.startswith(known)), None)
