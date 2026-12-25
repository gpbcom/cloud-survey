from __future__ import annotations

# Standard Library Imports.
from abc import ABC, abstractmethod
from logging import Logger, getLogger
from typing import Callable, ClassVar, Generic, Mapping, NoReturn, Optional, TypeVar, TypeVarTuple

# What names a product: a member of a `StrEnum` (e.g. a `CloudProvider`), or a source name.
Key = TypeVar("Key", bound=str)
# What the factory builds (e.g. `BaseChatModel`).
Product = TypeVar("Product")
# The types of the arguments every builder of the factory takes, in order (none for a crawler class).
Args = TypeVarTuple("Args")


class BaseFactory(ABC, Generic[Key, Product, *Args]):  # noqa: UP046 (explicit TypeVar and TypeVarTuple)
    """The base of the factories: find the builder of a key in a table, refuse a key with none, build the product.

    Attributes:
        PRODUCT (ClassVar[str]): What the factory builds, for the logs (e.g. `chat model`).
        logger (Logger): The factory logger.

    Notes:
        - A factory names its key, its product and the arguments of its builders as the type arguments, e.g.
          `BaseFactory[LLMProvider, BaseChatModel, LLMConfiguration]` for the chat models, each built from its
          settings by the builder of its provider. Its main table is given by `_builders`, and built by `_build`.
        - A factory building other products from other tables (e.g. the marketplace crawlers) looks them up with
          `_lookup`, which refuses a missing key the same way.
        - A missing key is refused by the factory's own `_unknown`, which logs it and raises the factory's error, named
          there so that every error raised comes from an `exception` module.
    """

    PRODUCT: ClassVar[str]

    def __init__(self, logger: Optional[Logger] = None) -> None:
        """Initialize the factory.

        Args:
            logger (Optional[Logger]): The factory logger, the one of the factory's module by default.
        """
        self.logger = logger if logger else getLogger(type(self).__module__)

    ############################
    # Internal Helpers Methods #
    ############################

    @abstractmethod
    def _builders(self) -> Mapping[Key, Callable[[*Args], Product]]:
        """Get the builder of each key of the factory's main table.

        Returns:
            Mapping[Key, Callable[[*Args], Product]]: The builders (a product class, or a method), by key.
        """

    @abstractmethod
    def _unknown(self, key: str, product: str) -> NoReturn:
        """Refuse a key no builder is found for: log it, then raise the factory's error.

        Args:
            key (str): The key.
            product (str): What the table builds, for the log (e.g. `marketplace crawler`).

        Raises:
            Exception: The factory's error.
        """

    def _lookup[K: str, Builder](
        self, builders: Mapping[K, Builder], key: K, product: str, unknown: Optional[Callable[[str, str], NoReturn]] = None
    ) -> Builder:
        """Find the builder of a key in a table.

        Args:
            builders (Mapping[K, Builder]): The builders, by key.
            key (K): The key.
            product (str): What the table builds, for the logs (e.g. `marketplace crawler`).
            unknown (Optional[Callable[[str, str], NoReturn]]): What refuses a missing key, `_unknown` by default.

        Returns:
            Builder: The builder of the key.

        Raises:
            Exception: The error of `unknown` (else of `_unknown`) when the table has no builder for the key.
        """
        builder = builders.get(key)
        if builder is None:
            (unknown if unknown else self._unknown)(str(key), product)
        self.logger.debug("Building the %s of %s.", product, key)
        return builder

    def _build(self, key: Key, *args: *Args) -> Product:
        """Build the product of a key, with the builder of the factory's main table.

        Args:
            key (Key): The key.
            *args (*Args): The arguments of the builder.

        Returns:
            Product: The product.

        Raises:
            Exception: The error of `_unknown` when no builder is found for the key.
        """
        return self._lookup(self._builders(), key, self.PRODUCT)(*args)
