# Standard Library Imports.
from datetime import date

# First Party Imports.
from storage.internals.sources.source_values import SourceValues


class MarketShareKey(SourceValues):
    """The key of a `market_shares` row.

    Attributes:
        segment (str): The segment.
        area (str): The area.
        period (date): The first day of the period.
        granularity (str): The kind of period, as stored (an enumeration value).
        device (str): The devices measured, as stored (an enumeration value).
        metric (str): What the share is a share of, as stored (an enumeration value).
        label (str): The label, as printed.
    """

    segment: str
    area: str
    period: date
    granularity: str
    device: str
    metric: str
    label: str
