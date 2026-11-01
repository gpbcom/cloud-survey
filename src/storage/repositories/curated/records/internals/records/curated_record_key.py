# First Party Imports.
from storage.repositories.internals.datasets.dataset_key import DatasetKey


class CuratedRecordKey(DatasetKey):
    """The key of a `curated_records` row.

    Attributes:
        key (str): The key of the record within its dataset.
    """

    key: str
