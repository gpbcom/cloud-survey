# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.markets.internals.shares.market_share_key import MarketShareKey


class MarketShareValues(MarketShareKey):
    """The columns of a `market_shares` row.

    Attributes:
        company (Optional[str]): The company of the label, `None` when it names none.
        value (float): The share.
        estimate (bool): Whether the share is an estimate.
        source_url (Optional[str]): The address of the share, `None` when unknown.
    """

    company: Optional[str]
    value: float
    estimate: bool
    source_url: Optional[str]
