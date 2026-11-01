# First Party Imports.
from storage.repositories.internals.keys.provider_parameters import ProviderParameters


class LabelSightingValues(ProviderParameters):
    """The values of a `label_sightings` row: a label seen in a dataset of a provider.

    Attributes:
        label_id (int): The source label.
        kind (str): The kind of the dataset (a `DatasetKind` value).
    """

    label_id: int
    kind: str
