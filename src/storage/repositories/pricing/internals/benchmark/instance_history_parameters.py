# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.pricing.internals.benchmark.instance_parameters import InstanceParameters


class InstanceHistoryParameters(InstanceParameters):
    """The parameters reading every stored on-demand instance price of some regions, current or closed.

    Attributes:
        regions (List[str]): The regions read.
        items (List[str]): The instance types read, every one when empty.
    """

    regions: List[str]
    items: List[str]
