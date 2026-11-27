from __future__ import annotations

# Standard Library Imports.
from typing import Dict, List

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.archive.survey.offer_version import OfferVersion
from models.configuration.storage.storage_settings import StorageSettings


class AwsFileJob(BaseModel):
    """A share of the region files of an AWS version, read and staged by one worker process.

    Attributes:
        offer (str): The offer read, e.g. `AmazonEC2`.
        version (OfferVersion): The version read.
        regions (List[str]): The regions read, every region of the version when empty.
        share (int): The rank of this share, from 0.
        shares (int): The shares of the version: this one reads every `shares`-th region from its rank.
        done (Dict[str, int]): The price files already read, with the prices each gave (skipped).
        delay_s (float): The wait before each file, in seconds.
        files_at_once (int): The files of the share downloaded at the same time.
        batch (int): The prices staged at once.
        storage (StorageSettings): The storage the worker opens to stage its prices.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    offer: str = Field(min_length=1, max_length=100, description="The offer read.", examples=["AmazonEC2"])
    version: OfferVersion = Field(description="The version read.")
    regions: List[str] = Field(default_factory=list, description="The regions read, every one when empty.")
    share: int = Field(ge=0, description="The rank of this share.", examples=[0])
    shares: int = Field(ge=1, description="The shares of the version.", examples=[8])
    done: Dict[str, int] = Field(default_factory=dict, description="The price files already read.")
    delay_s: float = Field(gt=0, le=60, description="The wait before each file.", examples=[0.2])
    files_at_once: int = Field(default=1, ge=1, le=16, description="The files downloaded at once.", examples=[2])
    batch: int = Field(default=5000, ge=1, description="The prices staged at once.", examples=[5000])
    storage: StorageSettings = Field(description="The storage the worker opens.")
