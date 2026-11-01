# First Party Imports.
from storage.internals.names.name_key import NameKey


class PatentInventorValues(NameKey):
    """The columns of a `patent_inventors` row.

    Attributes:
        publication_number (str): The publication.
        position (int): The rank of the inventor on the publication, from 0.
        name_key (str): The name, lower case, accents and punctuation removed.
    """

    publication_number: str
    position: int
    name_key: str
