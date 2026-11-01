# Standard Library Imports.
from datetime import datetime
from typing import List, TypedDict


class SweepParameters(TypedDict):
    """The parameters of the query counting the stale links of some companies.

    Attributes:
        companies (List[str]): The companies searched in full.
        since (datetime): When the search started: what it wrote is newer.
    """

    companies: List[str]
    since: datetime
