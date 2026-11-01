# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.prices.analysis.internals.products.ids_parameters import IdsParameters


class CompareKeyParameters(IdsParameters):
    """The parameters writing the comparison keys of some prices.

    Attributes:
        keys (List[str]): The key of each row (`ids`), empty when no item is named.
    """

    keys: List[str]
