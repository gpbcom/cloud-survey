# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class LiveStartParameters(ProviderParameters):
    """The parameters of the start of the live crawls of a provider.

    Attributes:
        kinds (List[str]): The source kinds of the backfilled rows.
    """

    kinds: List[str]
