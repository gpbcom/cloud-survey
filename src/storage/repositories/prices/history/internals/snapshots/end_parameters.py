# Standard Library Imports.
from datetime import datetime

# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class EndParameters(ProviderParameters):
    """The parameters of the end of the archived rows of a source.

    Attributes:
        kind (str): The source kind of the rows.
        service (str): The service of the rows.
        day (datetime): The day they end.
    """

    kind: str
    service: str
    day: datetime
