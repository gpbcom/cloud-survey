# Standard Library Imports.
from decimal import Decimal
from typing import List, Optional

# First Party Imports.
from storage.repositories.pricing.internals.catalog.provider_scope_parameters import ProviderScopeParameters
from storage.repositories.pricing.internals.series.price_change_parameters import PriceChangeParameters


class ItemCostParameters(PriceChangeParameters, ProviderScopeParameters):
    """The parameters of the monthly cheapest price of a usage profile item at some providers.

    Attributes:
        products (List[int]): The products of the item's concept, every product when empty.
        family (Optional[str]): The price family of the item, any family when `None`.
        units (List[str]): The units read (the item's and those converted to it).
        factors (List[Decimal]): The item's units in one unit read, for each unit read.
        models (List[str]): The pricing models read.
        term (str): The commitment term read.
        vcpu (Optional[Decimal]): The fewest vCPUs, any when `None`.
        memory_gib (Optional[Decimal]): The least memory in GiB, any when `None`.
        storage_gib (Optional[Decimal]): The least storage in GiB, any when `None`.
        os (Optional[str]): The operating system contained (an `ILIKE` pattern), any when `None`.
        regions (List[str]): The only regions read, every region when empty.
        cheapest (int): The cheapest current prices of a provider followed through their history.
    """

    products: List[int]
    family: Optional[str]
    units: List[str]
    factors: List[Decimal]
    models: List[str]
    term: str
    vcpu: Optional[Decimal]
    memory_gib: Optional[Decimal]
    storage_gib: Optional[Decimal]
    os: Optional[str]
    regions: List[str]
    cheapest: int
