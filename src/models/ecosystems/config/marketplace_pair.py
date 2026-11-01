from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class MarketplacePair(BaseModel):
    """A pair of marketplaces whose shared publishers are followed year by year.

    Attributes:
        provider (CloudProvider): The marketplace whose publishers are counted (the row).
        rival (CloudProvider): The marketplace they may also list on (the column).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The marketplace whose publishers are counted.")
    rival: CloudProvider = Field(description="The marketplace they may also list on.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def key(self) -> str:
        """Name the pair.

        Returns:
            str: `provider->rival`.
        """
        return f"{self.provider.value}->{self.rival.value}"
