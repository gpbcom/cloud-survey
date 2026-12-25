# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.pricing.internals.series.compute_region_parameters import ComputeRegionParameters
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters


class ComputePriceParameters(PriceChangeParameters, ComputeRegionParameters):
    """The parameters of the compute price series: those of their regions, read from a month end.

    Attributes:
        regions (List[str]): The `provider|region` pairs kept.
        limited (List[str]): The providers named in a pair, which keep only their named regions.
    """

    regions: List[str]
    limited: List[str]
