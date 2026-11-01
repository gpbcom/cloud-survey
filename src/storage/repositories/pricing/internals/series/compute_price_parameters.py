# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters


class ComputePriceParameters(PriceChangeParameters):
    """The parameters of the compute price series.

    Attributes:
        systems (List[str]): The operating systems kept (lower case).
        excluded (List[str]): The service name patterns left out.
        regions (List[str]): The `provider|region` pairs kept.
        limited (List[str]): The providers named in a pair, which keep only their named regions.
    """

    systems: List[str]
    excluded: List[str]
    regions: List[str]
    limited: List[str]
