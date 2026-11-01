# First Party Imports.
from storage.internals.names.name_key import NameKey


class PatentAssigneeValues(NameKey):
    """The columns of a `patent_assignees` row.

    Attributes:
        publication_number (str): The publication.
        position (int): The rank of the assignee on the publication, from 0.
        original (bool): Whether the assignee is an original one (a current one otherwise).
    """

    publication_number: str
    position: int
    original: bool
