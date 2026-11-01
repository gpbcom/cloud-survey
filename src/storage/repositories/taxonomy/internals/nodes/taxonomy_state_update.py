# Standard Library Imports.
from datetime import datetime

# Third Party Imports.
from sqlalchemy import ColumnElement

# First Party Imports.
from storage.internals.revisions.revision_update import RevisionUpdate


class TaxonomyStateUpdate(RevisionUpdate):
    """The columns of the taxonomy state a seed sets.

    Attributes:
        seed_hash (str): The hash of the seed files applied.
        seeded_at (ColumnElement[datetime]): When the seed was applied (`now()`).
    """

    seed_hash: str
    seeded_at: ColumnElement[datetime]
