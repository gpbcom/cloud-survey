# Standard Library Imports.
from typing import TypedDict


class PatentClassValues(TypedDict):
    """The columns of a `patent_classifications` row.

    Attributes:
        publication_number (str): The publication.
        cpc (str): The CPC class.
        main (bool): Whether it is the main class of the publication.
    """

    publication_number: str
    cpc: str
    main: bool
