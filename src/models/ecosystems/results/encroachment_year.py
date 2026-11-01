from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.enums import CloudProvider


class EncroachmentYear(BaseModel):
    """A platform's launches of a year, and how many went into categories its partners already held.

    Attributes:
        provider (CloudProvider): The platform.
        year (int): The year of the launches.
        launches (int): Its dated launches that year with a kept category.
        into_partners (int): Those in at least one category with a partner's dated listing of an earlier year.
        share (float): `into_partners / launches`.
        held (float): The share of the platform's categories (those with one of its products) where a partner had a
            dated listing in an earlier year: the share expected if the launches ignored the partners.
    """

    model_config = ConfigDict(frozen=True)

    provider: CloudProvider = Field(description="The platform.")
    year: int = Field(ge=1950, le=2100, description="The year of the launches.")
    launches: int = Field(ge=1, description="Its dated launches that year.")
    into_partners: int = Field(ge=0, description="Those into a category its partners already held.")
    share: float = Field(ge=0, le=1, description="The share of the launches into partners' categories.")
    held: float = Field(ge=0, le=1, description="The share of the platform's categories its partners held.")
