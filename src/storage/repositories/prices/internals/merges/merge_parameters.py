# Standard Library Imports.
from typing import List

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters
from storage.repositories.prices.internals.merges.run_parameters import RunParameters


class MergeParameters(RunParameters, ProviderParameters):
    """The parameters of the merge of a price crawl.

    Attributes:
        sources (List[str]): The sources the crawl read whole.
    """

    sources: List[str]
