from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider
from models.pricing.enums import LeftOutReason


class LeftOutService(BaseModel):
    """A service picked that the price evolution chart does not draw, and why.

    Attributes:
        provider (CloudProvider): Its provider.
        name (str): Its name (or what its line was, for a line over the most drawn).
        reason (LeftOutReason): Why it is not drawn.
        detail (str): What precises the reason, e.g. the units it is priced in.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="Its provider.")
    name: str = Field(min_length=1, max_length=300, description="Its name.")
    reason: LeftOutReason = Field(description="Why it is not drawn.")
    detail: str = Field(default="", max_length=200, description="What precises the reason.")
