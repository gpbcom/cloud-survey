# Standard Library Imports.
from typing import List, TypedDict


class ProviderScopeParameters(TypedDict):
    """The parameters of the priced categories of some providers.

    Attributes:
        providers (List[str]): The providers, every provider when empty.
    """

    providers: List[str]
