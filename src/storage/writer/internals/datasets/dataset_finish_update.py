# Standard Library Imports.
from typing import NotRequired, Optional

# First Party Imports.
from storage.writer.internals.datasets.dataset_size_update import DatasetSizeUpdate


class DatasetFinishUpdate(DatasetSizeUpdate):
    """The columns of a dataset whose crawl is over.

    Attributes:
        in_progress (bool): Whether a crawl is writing the dataset (no longer).
        current_crawl_id (Optional[int]): The crawl writing the dataset (none any more).
        last_crawl_id (NotRequired[int]): The crawl over, given when it succeeded.
    """

    in_progress: bool
    current_crawl_id: Optional[int]
    last_crawl_id: NotRequired[int]
