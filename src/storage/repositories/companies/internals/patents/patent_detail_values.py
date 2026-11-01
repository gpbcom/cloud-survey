# Standard Library Imports.
from typing import Optional

# First Party Imports.
from storage.repositories.companies.internals.patents.patent_values import PatentValues


class PatentDetailValues(PatentValues):
    """The columns of a `patents` row written from the publication's page.

    Attributes:
        family_id (Optional[str]): The family of the publication, `None` when unknown.
        abstract (Optional[str]): The abstract, `None` when the page has none.
        claims (Optional[int]): The number of claims, `None` when unknown.
    """

    family_id: Optional[str]
    abstract: Optional[str]
    claims: Optional[int]
