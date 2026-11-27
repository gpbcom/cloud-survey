from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class PriceHistoryFill(BaseModel):
    """What a fill of the price history did: the archive survey, the backfill and the service matching.

    Attributes:
        ended (int): The price rows the backfill ended.
        inserted (int): The price rows the backfill inserted.
        compared (int): The prices given a comparison key after the backfill.
        matched (int): The services filed under service concepts by the language model.
        language_model (bool): Whether a language model matches the services (its API key set).
        failures (List[str]): Why the steps that failed did, in run order (the next steps still ran).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    ended: int = Field(default=0, ge=0, description="The price rows ended by the backfill.", examples=[120])
    inserted: int = Field(default=0, ge=0, description="The price rows inserted by the backfill.", examples=[48000])
    compared: int = Field(default=0, ge=0, description="The prices compared after the backfill.", examples=[300])
    matched: int = Field(default=0, ge=0, description="The services matched by the language model.", examples=[42])
    language_model: bool = Field(default=False, description="Whether a language model matches the services.")
    failures: List[str] = Field(
        default_factory=list,
        description="Why the steps that failed did.",
        examples=[["The archive survey failed: the Wayback Machine did not answer."]],
    )
