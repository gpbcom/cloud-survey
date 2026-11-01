# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.pricing.internals.evolution.item_sample_parameters import ItemSampleParameters


class BridgeParameters(ItemSampleParameters):
    """The parameters of the current prices of some services whose item has archived page prices.

    Attributes:
        archived (List[str]): The comparison keys of the archived page prices.
        page_providers (List[str]): The providers whose pricing pages show one region.
        page_regions (List[str]): That region, for each of them.
    """

    archived: List[str]
    page_providers: List[str]
    page_regions: List[str]
