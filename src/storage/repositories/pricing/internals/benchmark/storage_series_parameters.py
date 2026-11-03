# Standard Library Imports.
from datetime import date
from typing import List

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters


class StorageSeriesParameters(ProviderParameters, PriceChangeParameters):
    """The parameters reading the monthly stored price of a storage item over time.

    Attributes:
        services (List[str]): Its services (live, archived list and archived page ones).
        regions (List[str]): Its regions.
        units (List[str]): Its units, each read as per gigabyte and month.
        pattern (str): A pattern of its labels (`since`, the first month read, from `PriceChangeParameters`).
        until (date): The last month read.
    """

    services: List[str]
    regions: List[str]
    units: List[str]
    pattern: str
    until: date
