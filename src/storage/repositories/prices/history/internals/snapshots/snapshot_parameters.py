# Standard Library Imports.
from datetime import datetime
from typing import Optional

# First Party Imports.
from storage.repositories.prices.history.internals.snapshots.live_start_parameters import LiveStartParameters
from storage.repositories.prices.internals.merges.run_parameters import RunParameters


class SnapshotParameters(LiveStartParameters, RunParameters):
    """The parameters of the merge of a dated snapshot.

    Attributes:
        day (datetime): When the snapshot applied.
        live (datetime): When the live crawls started.
        until (Optional[datetime]): The day of the next snapshot already merged, `None` when none is.
    """

    day: datetime
    live: datetime
    until: Optional[datetime]
