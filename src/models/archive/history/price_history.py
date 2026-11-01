from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.archive.history.key_reset import KeyReset
from models.cloud.enums import CloudProvider


class PriceHistory(BaseModel):
    """What the price history analyses must know about the stored history, read from `conf/prices/history.yaml`.

    Attributes:
        key_resets (List[KeyReset]): The spans when keys or fingerprints changed for a code reason.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key_resets: List[KeyReset] = Field(default_factory=list, description="The key and fingerprint resets.")

    ############################
    # Publicly Exposed Methods #
    ############################

    def reset(self, provider: CloudProvider, day: date) -> bool:
        """Tell whether a change of a provider on a day is a reset.

        Args:
            provider (CloudProvider): The provider.
            day (date): The day of the change.

        Returns:
            bool: Whether a key reset covers it.
        """
        return any(entry.covers(provider, day) for entry in self.key_resets)
