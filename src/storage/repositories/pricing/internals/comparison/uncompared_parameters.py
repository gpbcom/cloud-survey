# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class UncomparedParameters(ProviderParameters):
    """The parameters of a batch of the page prices of a provider without comparison key.

    Attributes:
        after (int): The last row read, the batch starting after it.
        limit (int): The most rows read.
    """

    after: int
    limit: int
