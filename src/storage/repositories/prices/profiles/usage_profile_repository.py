from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import ClassVar, List, Optional

# Third Party Imports.
from pydantic import ValidationError
from sqlalchemy import RowMapping, Table, text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from models.cloud.enums import PriceOrigin
from models.cloud.prices.profiles.usage_profile import UsageProfile
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.internals.names.name_key import NameKey
from storage.mappers.row_store import RowStore
from storage.repositories.prices.profiles.internals.profiles.profile_page_parameters import ProfilePageParameters
from storage.tables.base import Base
from storage.tables.prices.usage_profile_row import UsageProfileRow


class UsageProfileRepository:
    """Create, read, update, delete and list the workloads whose cost is compared across the providers.

    Attributes:
        READ (ClassVar[str]): The SQL of a listed profile, by name.
        LIST (ClassVar[str]): The SQL of a page of the listed profiles, by name.
        REMOVED (ClassVar[str]): The SQL of the names of the shipped profiles a person deleted.
        PURGE (ClassVar[str]): The SQL removing a deleted shipped profile, before a profile of its name is created.
        SOFT_DELETE (ClassVar[str]): The SQL marking a shipped profile deleted.
        HARD_DELETE (ClassVar[str]): The SQL removing a profile written by a person (its quotes on cascade).
        RESTORE (ClassVar[str]): The SQL listing the shipped profiles again, unchanged, their quotes cleared, with
            the number restored.
        CLEAR_QUOTES (ClassVar[str]): The SQL removing the cached quotes of a profile.
        CONCEPTS (ClassVar[str]): The SQL of the names of the service concepts an item may price.
        database (Database): The open database.
        table (Table): The `usage_profiles` table.
        rows (RowStore[UsageProfile]): The single-row operations.
        logger (Logger): The repository logger.

    Notes:
        - A shipped profile (origin `crawler`, from `conf/prices/usage-profiles.yaml`) deleted by a person is only
          marked deleted (`deleted_at`): `read` and `list` leave it out, and the seeder never writes it again until
          `restore_defaults`. A profile written by a person is removed for good.
        - Every write clears the cached quotes of the profile (`price_quotes`), which no longer cost it.
        - Creating a profile under the name of a deleted shipped one removes that one for good first.
    """

    READ: ClassVar[str] = "SELECT * FROM usage_profiles WHERE name = :name AND deleted_at IS NULL"
    LIST: ClassVar[str] = (
        "SELECT * FROM usage_profiles WHERE deleted_at IS NULL ORDER BY name LIMIT :limit OFFSET :offset"
    )
    REMOVED: ClassVar[str] = "SELECT name FROM usage_profiles WHERE deleted_at IS NOT NULL ORDER BY name"
    PURGE: ClassVar[str] = "DELETE FROM usage_profiles WHERE name = :name AND deleted_at IS NOT NULL"
    SOFT_DELETE: ClassVar[str] = (
        "UPDATE usage_profiles SET deleted_at = now() "
        f"WHERE name = :name AND origin = '{PriceOrigin.CRAWLER.value}' AND deleted_at IS NULL"
    )
    HARD_DELETE: ClassVar[str] = (
        f"DELETE FROM usage_profiles WHERE name = :name AND origin <> '{PriceOrigin.CRAWLER.value}'"
    )
    RESTORE: ClassVar[str] = (
        "WITH restored AS (UPDATE usage_profiles SET deleted_at = NULL, edited = false "
        f"WHERE origin = '{PriceOrigin.CRAWLER.value}' AND (deleted_at IS NOT NULL OR edited) RETURNING name), "
        "cleared AS (DELETE FROM price_quotes WHERE profile IN (SELECT name FROM restored)) "
        "SELECT count(*) FROM restored"
    )
    CLEAR_QUOTES: ClassVar[str] = "DELETE FROM price_quotes WHERE profile = :name"
    CONCEPTS: ClassVar[str] = "SELECT DISTINCT name FROM service_concepts ORDER BY name"

    def __init__(self, database: Database, logger: Optional[Logger] = None) -> None:
        """Initialize the repository.

        Args:
            database (Database): The open database.
            logger (Optional[Logger]): The repository logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.table: Table = Base.metadata.tables[UsageProfileRow.__tablename__]
        self.rows = RowStore(database, self.table, UsageProfile, "usage profile")
        self.logger.debug("Repository of the usage profiles ready.")

    ############################
    # Internal Helpers Methods #
    ############################

    def _profile(self, row: RowMapping) -> UsageProfile:
        """Read a row back into its profile.

        Args:
            row (RowMapping): The row.

        Returns:
            UsageProfile: The profile.

        Raises:
            StorageReadError: If the row does not validate as a profile.
        """
        try:
            return UsageProfile.model_validate({name: row[name] for name in UsageProfile.model_fields if name in row})
        except ValidationError as e:
            self.logger.error("The stored usage profile %s does not validate: %s", row.get("name"), e)
            raise StorageReadError("usage profile", str(e)) from e

    async def _write(self, sql: str, key: NameKey) -> int:
        """Run a write of one profile, then clear its cached quotes, in one transaction.

        Args:
            sql (str): The statement.
            key (NameKey): The profile.

        Returns:
            int: The profiles written.

        Raises:
            StorageWriteError: If it cannot be written.
        """
        try:
            async with self.database.connect() as connection, connection.begin():
                changed = (await connection.execute(text(sql), key)).rowcount
                await connection.execute(text(self.CLEAR_QUOTES), key)
        except SQLAlchemyError as e:
            self.logger.error("The usage profile %s cannot be written: %s", key["name"], e)
            raise StorageWriteError("usage profile", str(e)) from e
        self.logger.debug("%d usage profile rows of %s written, their quotes cleared.", changed, key["name"])
        return changed

    ############################
    # Publicly Exposed Methods #
    ############################

    async def create(self, value: UsageProfile) -> UsageProfile:
        """Insert a usage profile.

        Args:
            value (UsageProfile): The profile.

        Returns:
            UsageProfile: The profile, as stored.

        Raises:
            StorageWriteError: If a listed profile has that name or it cannot be written.
        """
        self.logger.debug("Creating the usage profile %s.", value.name)
        if await self._write(self.PURGE, NameKey(name=value.name)):
            self.logger.info("The deleted shipped usage profile %s is replaced by a new one.", value.name)
        created = await self.rows.create(value)
        self.logger.info("Usage profile %s created.", value.name)
        return created

    async def read(self, name: str) -> Optional[UsageProfile]:
        """Read a listed usage profile.

        Args:
            name (str): Its name.

        Returns:
            Optional[UsageProfile]: The profile, `None` when there is none (or it was deleted).

        Raises:
            StorageReadError: If it cannot be read.
        """
        self.logger.debug("Reading the usage profile %s.", name)
        try:
            async with self.database.connect() as connection:
                row = (await connection.execute(text(self.READ), NameKey(name=name))).mappings().first()
        except SQLAlchemyError as e:
            self.logger.error("The usage profile %s cannot be read: %s", name, e)
            raise StorageReadError("usage profile", str(e)) from e
        if row is None:
            self.logger.warning("No usage profile %s.", name)
            return None
        return self._profile(row)

    async def update(self, value: UsageProfile) -> bool:
        """Replace a listed usage profile, its cached quotes cleared.

        Args:
            value (UsageProfile): The profile.

        Returns:
            bool: Whether it existed (a deleted profile is not updated).

        Raises:
            StorageReadError: If it cannot be read first.
            StorageWriteError: If it cannot be written.
        """
        self.logger.debug("Updating the usage profile %s.", value.name)
        if await self.read(value.name) is None:
            self.logger.warning("No usage profile %s to update.", value.name)
            return False
        updated = await self.rows.update(value)
        await self._write(self.CLEAR_QUOTES, NameKey(name=value.name))
        self.logger.info("Usage profile %s updated.", value.name)
        return updated

    async def delete(self, name: str) -> bool:
        """Delete a usage profile and its quotes: a shipped one is marked deleted, one of a person removed.

        Args:
            name (str): Its name.

        Returns:
            bool: Whether there was one listed.

        Raises:
            StorageWriteError: If it cannot be removed.
        """
        self.logger.debug("Deleting the usage profile %s.", name)
        key = NameKey(name=name)
        if await self._write(self.SOFT_DELETE, key):
            self.logger.info("Shipped usage profile %s marked deleted (restorable).", name)
            return True
        deleted = bool(await self._write(self.HARD_DELETE, key))
        if deleted:
            self.logger.info("Usage profile %s deleted.", name)
        else:
            self.logger.warning("No usage profile %s to delete.", name)
        return deleted

    async def list(self, offset: int = 0, limit: Optional[int] = None) -> List[UsageProfile]:
        """List the usage profiles, by name, the deleted shipped ones left out.

        Args:
            offset (int): The rows skipped.
            limit (Optional[int]): The most rows returned, every one when `None`.

        Returns:
            List[UsageProfile]: The profiles.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the usage profiles from %d.", offset)
        parameters = ProfilePageParameters(offset=offset, limit=limit)
        try:
            async with self.database.connect() as connection:
                rows = (await connection.execute(text(self.LIST), parameters)).mappings().all()
        except SQLAlchemyError as e:
            self.logger.error("The usage profiles cannot be listed: %s", e)
            raise StorageReadError("usage profiles", str(e)) from e
        listed = [self._profile(row) for row in rows]
        self.logger.debug("%d usage profiles listed.", len(listed))
        return listed

    async def removed(self) -> List[str]:
        """List the names of the shipped profiles a person deleted (never written again by the seeder).

        Returns:
            List[str]: Their names.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the deleted shipped usage profiles.")
        try:
            async with self.database.connect() as connection:
                names = (await connection.execute(text(self.REMOVED))).scalars().all()
        except SQLAlchemyError as e:
            self.logger.error("The deleted usage profiles cannot be listed: %s", e)
            raise StorageReadError("usage profiles", str(e)) from e
        self.logger.debug("%d shipped usage profiles are deleted.", len(names))
        return [str(name) for name in names]

    async def restore_defaults(self) -> int:
        """List the shipped profiles deleted again and mark the changed ones unchanged, their quotes cleared.

        Returns:
            int: The shipped profiles restored.

        Raises:
            StorageWriteError: If they cannot be written.

        Notes:
            Their content is written back from the file by the next `UsageProfileSeeder.seed`.
        """
        self.logger.debug("Restoring the shipped usage profiles.")
        try:
            async with self.database.connect() as connection, connection.begin():
                restored = int((await connection.execute(text(self.RESTORE))).scalar_one())
        except SQLAlchemyError as e:
            self.logger.error("The shipped usage profiles cannot be restored: %s", e)
            raise StorageWriteError("usage profiles", str(e)) from e
        self.logger.info("%d shipped usage profiles restored.", restored)
        return restored

    async def concept_names(self) -> List[str]:
        """List the names of the service concepts an item of a profile may price (Correspondences tab).

        Returns:
            List[str]: The distinct names, sorted.

        Raises:
            StorageReadError: If they cannot be read.
        """
        self.logger.debug("Listing the names of the service concepts.")
        try:
            async with self.database.connect() as connection:
                names = (await connection.execute(text(self.CONCEPTS))).scalars().all()
        except SQLAlchemyError as e:
            self.logger.error("The service concept names cannot be read: %s", e)
            raise StorageReadError("service concepts", str(e)) from e
        if not names:
            self.logger.warning("No service concept is stored: the items can only name a price family.")
        self.logger.debug("%d service concept names read.", len(names))
        return [str(name) for name in names]
