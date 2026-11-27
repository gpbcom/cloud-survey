from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.cloud.prices.stored.price_source import PriceSource


class AwsFileShare(BaseModel):
    """What a worker staged of its share of an AWS version: the snapshots to merge, and the files read.

    Attributes:
        runs (Dict[str, str]): The staging run of each region file read, by file (its `source_url`).
        staged (int): The prices staged.
        reads (List[PriceSource]): The files read whole, recorded once merged (a later backfill skips them).
        failures (List[str]): The files not read whole (the version is then not recorded whole).
        error (Optional[str]): Why the share stopped (the storage or the crawler failed), `None` when it did not.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    runs: Dict[str, str] = Field(default_factory=dict, description="The staging run of each file.")
    staged: int = Field(default=0, ge=0, description="The prices staged.", examples=[812000])
    reads: List[PriceSource] = Field(default_factory=list, description="The files read whole.")
    failures: List[str] = Field(default_factory=list, description="The files not read whole.")
    error: Optional[str] = Field(default=None, description="Why the share stopped.")
