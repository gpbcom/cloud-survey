# First Party Imports.
from storage.internals.names.name_key import NameKey


class ProductLaunchKey(NameKey):
    """The key of a `product_launches` row.

    Attributes:
        crawler (str): The crawler of the product.
    """

    crawler: str
