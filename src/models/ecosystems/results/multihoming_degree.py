from __future__ import annotations

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class MultihomingDegree(BaseModel):
    """How many publishers list on a given number of marketplaces, today.

    Attributes:
        marketplaces (int): The number of marketplaces.
        publishers (int): The publishers listed on exactly that many.
    """

    model_config = ConfigDict(frozen=True)

    marketplaces: int = Field(ge=1, description="The number of marketplaces.")
    publishers: int = Field(ge=0, description="The publishers listed on exactly that many.")
