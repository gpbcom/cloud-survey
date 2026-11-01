from __future__ import annotations

# Standard Library Imports.
from datetime import date

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class OfferVersion(BaseModel):
    """One published version of an offer of the AWS Price List archive.

    Attributes:
        version (str): The version identifier (its publication time, `YYYYMMDDhhmmss`).
        begins (date): The day it took effect.
    """

    model_config = ConfigDict(frozen=True)

    version: str = Field(min_length=8, max_length=20, pattern=r"^\d+$", description="The version identifier.")
    begins: date = Field(description="The day it took effect.")
