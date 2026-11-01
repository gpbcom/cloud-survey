# Standard Library Imports.
from datetime import datetime
from typing import NotRequired, Optional

# First Party Imports.
from storage.internals.revisions.revision_update import RevisionUpdate


class DatasetStartUpdate(RevisionUpdate):
    """The columns of a dataset whose crawl starts.

    Attributes:
        crawled_at (datetime): When the crawl started.
        in_progress (bool): Whether the crawl is running.
        current_crawl_id (Optional[int]): The crawl, while it is running.
        label (NotRequired[str]): A readable name of the dataset source, given when known.
    """

    crawled_at: datetime
    in_progress: bool
    current_crawl_id: Optional[int]
    label: NotRequired[str]
