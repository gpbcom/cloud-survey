# First Party Imports.
from storage.repositories.companies.internals.profiles.inventor_profile_changes import InventorProfileChanges


class InventorProfileValues(InventorProfileChanges):
    """The columns of an `inventor_profiles` row.

    Attributes:
        name_key (str): The name, lower case, accents and punctuation removed (the key).
    """

    name_key: str
