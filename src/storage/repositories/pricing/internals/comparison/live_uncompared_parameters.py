# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class LiveUncomparedParameters(ProviderParameters):
    """The parameters of a batch of the current API prices of a provider without comparison key.

    Attributes:
        after (str): The last key read, the batch starting after it.
        limit (int): The most rows read.
    """

    after: str
    limit: int
