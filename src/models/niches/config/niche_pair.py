from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class NichePair(BaseModel):
    """A pair of providers whose overlap is followed year by year.

    Attributes:
        provider (CloudProvider): The provider under pressure (the row of the overlap).
        rival (CloudProvider): The provider pressing on it (the column of the overlap).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: CloudProvider = Field(description="The provider under pressure.")
    rival: CloudProvider = Field(description="The provider pressing on it.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def key(self) -> str:
        """Name the pair.

        Returns:
            str: `provider<-rival`.
        """
        return f"{self.provider.value}<-{self.rival.value}"
