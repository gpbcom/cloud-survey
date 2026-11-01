# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.pricing.internals.evolution.unit_sample_parameters import UnitSampleParameters


class ItemSampleParameters(UnitSampleParameters):
    """The parameters of a sample of the current prices of some services, with what their items are read from.

    Attributes:
        units (List[str]): The units read (those converted to the unit compared).
        regions (List[str]): The only regions read, every region when empty.
    """

    units: List[str]
    regions: List[str]
