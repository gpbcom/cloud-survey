# Standard Library Imports.
from decimal import Decimal
from typing import List, NotRequired

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class CandidateParameters(ProviderParameters):
    """The parameters of the candidate prices of a usage item.

    Attributes:
        unit (str): The unit of the item.
        models (List[str]): The pricing models wanted.
        term (str): The commitment term wanted.
        limit (int): The most candidates.
        unavailable (List[str]): The statuses of the prices that cannot be ordered any more.
        products (NotRequired[List[int]]): The products of the item's concept, given when it has one.
        family (NotRequired[str]): The price family of the item, given when it has one.
        os (NotRequired[str]): The operating system pattern, given when one is required.
        region (NotRequired[str]): The region wanted, given when one is.
        minimum_vcpu (NotRequired[Decimal]): The least number of virtual CPUs, given when required.
        minimum_memory_gib (NotRequired[Decimal]): The least memory, given when required.
        minimum_storage_gib (NotRequired[Decimal]): The least storage, given when required.
    """

    unit: str
    models: List[str]
    term: str
    limit: int
    unavailable: List[str]
    products: NotRequired[List[int]]
    family: NotRequired[str]
    os: NotRequired[str]
    region: NotRequired[str]
    minimum_vcpu: NotRequired[Decimal]
    minimum_memory_gib: NotRequired[Decimal]
    minimum_storage_gib: NotRequired[Decimal]
