# Standard Library Imports.
from datetime import datetime
from typing import Optional

# First Party Imports.
from storage.repositories.internals.datasets.dataset_key import DatasetKey


class DatasetValues(DatasetKey):
    """The columns of a new `datasets` row.

    Attributes:
        kind (str): The kind of the dataset, as stored (an enumeration value).
        label (Optional[str]): The label of the dataset, `None` when it has none.
        crawled_at (datetime): When the dataset was crawled.
        size (int): The items of the dataset.
    """

    kind: str
    label: Optional[str]
    crawled_at: datetime
    size: int
