from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class PairOverlap(BaseModel):
    """The overlap of two providers' niches in a year.

    Attributes:
        provider (CloudProvider): The provider under pressure (the row).
        rival (CloudProvider): The provider pressing on it (the column).
        year (int): The year.
        alpha (float): The MacArthur-Levins overlap Σ pᵢpⱼ / Σ pᵢ², asymmetric. It can exceed 1 when the rival is
            more concentrated on the provider's domains than the provider itself.
        pianka (float): The symmetric Pianka overlap, from 0 to 1.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The provider under pressure.")
    rival: CloudProvider = Field(description="The provider pressing on it.")
    year: int = Field(ge=1950, le=2100, description="The year.")
    alpha: float = Field(ge=0, description="The MacArthur-Levins overlap.")
    pianka: float = Field(ge=0, le=1, description="The Pianka overlap.")
