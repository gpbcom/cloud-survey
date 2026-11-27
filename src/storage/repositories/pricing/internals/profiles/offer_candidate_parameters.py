# Standard Library Imports.
from decimal import Decimal
from typing import List, Optional

# First Party Imports.
from storage.repositories.pricing.internals.profiles.concept_scope_parameters import ConceptScopeParameters


class OfferCandidateParameters(ConceptScopeParameters):
    """The parameters of the offers an item of a use case may use (its concept read from `concept`, if any).

    Attributes:
        family (Optional[str]): The price family of the item, if any.
        units (List[str]): The units read (the item's and those converted to it).
        factors (List[Decimal]): The item's units in one unit read, for each unit read.
        models (List[str]): The pricing models read.
        terms (List[str]): The commitment terms read.
        vcpu (Optional[Decimal]): The fewest vCPUs, any when `None`.
        memory_gib (Optional[Decimal]): The least memory in GiB, any when `None`.
        storage_gib (Optional[Decimal]): The least storage in GiB, any when `None`.
        os (Optional[str]): The operating system contained (an `ILIKE` pattern), any when `None`.
        regions (List[str]): The only regions read, every region when empty.
        cheapest (int): The cheapest offers kept per provider, region and pricing model.
    """

    family: Optional[str]
    units: List[str]
    factors: List[Decimal]
    models: List[str]
    terms: List[str]
    vcpu: Optional[Decimal]
    memory_gib: Optional[Decimal]
    storage_gib: Optional[Decimal]
    os: Optional[str]
    regions: List[str]
    cheapest: int
