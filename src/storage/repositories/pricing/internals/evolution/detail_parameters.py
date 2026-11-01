# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.prices.analysis.internals.products.dimension_parameters import DimensionParameters
from storage.repositories.pricing.internals.evolution.unit_sample_parameters import UnitSampleParameters


class DetailParameters(UnitSampleParameters, DimensionParameters):
    """The parameters of the priced dimensions of a service with the longest history.

    Attributes:
        units (List[str]): The normalised units of the dimensions.
    """

    units: List[str]
