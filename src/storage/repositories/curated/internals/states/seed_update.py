# Standard Library Imports.
from datetime import datetime

# First Party Imports.
from storage.internals.revisions.revision_update import RevisionUpdate


class SeedUpdate(RevisionUpdate):
    """The columns an upsert recording a seed replaces.

    Attributes:
        seed_hash (str): The hash of the file applied.
        seeded_at (datetime): When the file was applied.
    """

    seed_hash: str
    seeded_at: datetime
