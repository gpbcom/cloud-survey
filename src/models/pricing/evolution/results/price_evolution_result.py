from __future__ import annotations

# Standard Library Imports.
from typing import List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.pricing.enums import PriceLineMode
from models.pricing.evolution.results.left_out_service import LeftOutService
from models.pricing.evolution.results.price_evolution_line import PriceEvolutionLine


class PriceEvolutionResult(BaseModel):
    """What the price evolution chart draws.

    Attributes:
        mode (PriceLineMode): What a line shows.
        unit (str): The unit of the values, e.g. `USD per vcpu-hour`.
        lines (List[PriceEvolutionLine]): The lines, the services picked first, then their equivalents.
        left_out (List[LeftOutService]): The services picked not drawn, and why.
        sources (List[str]): Where the history of each provider drawn comes from, e.g. `Azure: archived pages
            2012-01 to 2026-04, then live`.
        message (str): What the chart says above the lines (empty when nothing needs saying).
    """

    model_config = ConfigDict(frozen=True)

    mode: PriceLineMode = Field(description="What a line shows.")
    unit: str = Field(default="", max_length=200, description="The unit of the values.")
    lines: List[PriceEvolutionLine] = Field(default_factory=list, description="The lines.")
    left_out: List[LeftOutService] = Field(default_factory=list, description="The services not drawn.")
    sources: List[str] = Field(default_factory=list, description="Where each provider's history comes from.")
    message: str = Field(default="", max_length=2000, description="What the chart says.")
