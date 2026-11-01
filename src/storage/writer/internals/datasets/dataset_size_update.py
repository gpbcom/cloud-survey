# First Party Imports.
from storage.internals.revisions.revision_update import RevisionUpdate


class DatasetSizeUpdate(RevisionUpdate):
    """The columns of a dataset written.

    Attributes:
        size (int): The number of items still listed by the website.
    """

    size: int
