# Standard Library Imports.
from decimal import Decimal
from typing import List

# First Party Imports.
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters


class ItemPriceParameters(PriceChangeParameters, ProviderScopeParameters):
    """The parameters of the monthly prices of some priced items, followed across their sources.

    Attributes:
        groups (List[str]): The line of each item (a service id, or a provider).
        sku_keys (List[str]): The key of each item's current price.
        compare_keys (List[str]): The comparison key of each item, empty when none is read.
        units (List[str]): The units read.
        factors (List[Decimal]): The units compared in one unit read, for each unit read.
        page_providers (List[str]): The providers whose pricing pages show one region.
        page_regions (List[str]): That region, for each of them.
        regions (List[str]): The only regions read, every region when empty.
        on_demand (bool): Whether only the on-demand prices are read.
    """

    groups: List[str]
    sku_keys: List[str]
    compare_keys: List[str]
    units: List[str]
    factors: List[Decimal]
    page_providers: List[str]
    page_regions: List[str]
    regions: List[str]
    on_demand: bool
