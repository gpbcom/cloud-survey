from __future__ import annotations

# Standard Library Imports.
from datetime import date
from typing import List, Optional

# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field

# First Party Imports.
from models.archive.survey.offer_version import OfferVersion


class OfferVersions(BaseModel):
    """The published versions of one offer of the AWS Price List archive.

    Attributes:
        offer (str): The offer code, e.g. `AmazonEC2`.
        versions (int): The versions still served.
        first (Optional[date]): The effective start of the oldest version, `None` without any.
        last (Optional[date]): The effective start of the newest version, `None` without any.
        history (List[OfferVersion]): Every version, the oldest first.
    """

    model_config = ConfigDict(frozen=True)

    offer: str = Field(min_length=1, max_length=100, description="The offer code.")
    versions: int = Field(default=0, ge=0, description="The versions still served.")
    first: Optional[date] = Field(default=None, description="The effective start of the oldest version.")
    last: Optional[date] = Field(default=None, description="The effective start of the newest version.")
    history: List[OfferVersion] = Field(default_factory=list, description="Every version, the oldest first.")
