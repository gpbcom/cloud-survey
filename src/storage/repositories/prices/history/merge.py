from __future__ import annotations

# Standard Library Imports.
import zlib
from datetime import datetime
from logging import Logger, getLogger
from typing import ClassVar, Optional, Sequence, Tuple

# Third Party Imports.
from sqlalchemy import Table, text
from sqlalchemy.exc import SQLAlchemyError

# First Party Imports.
from storage.engine.database import Database
from storage.exception import StorageReadError, StorageWriteError
from storage.internals.locks.advisory_lock_parameters import AdvisoryLockParameters
from storage.repositories.prices.history.internals.snapshots.end_parameters import EndParameters
from storage.repositories.prices.history.internals.snapshots.history_statements import HistoryStatements
from storage.repositories.prices.history.internals.snapshots.live_start_parameters import LiveStartParameters
from storage.repositories.prices.history.internals.snapshots.snapshot_parameters import SnapshotParameters


class HistoryMerge:
    """Merge a dated snapshot of past prices (an archived price list, an archived page) into the price history.

    Attributes:
        LOCK_KIND (ClassVar[int]): The first key of the advisory lock, the one of the live merge (`StagedMerge`): a
            backfill and a crawl of a provider never merge at once.
        SNAPSHOT (ClassVar[str]): The temporary table holding the snapshot, one row per key.
        LOCK (ClassVar[str]): The statement taking the advisory lock of a provider until the end of the transaction.
        ARCHIVED (ClassVar[str]): The SQL condition of an archived row (`h`) of the provider and backfilled kinds.
        UNTIL (ClassVar[str]): The day of the next snapshot already merged (`:until`), as a timestamp.
        COPY (ClassVar[str]): Copies the staged snapshot into its temporary table, one row per key.
        INDEX (ClassVar[str]): Indexes the temporary table by key.
        RESUMED (ClassVar[str]): The CTE giving back, from `until`, its old price to each row of `old` (an `id` and its
            `old_end`) going beyond.
        UNLISTED (ClassVar[str]): The SQL condition of an archived row (`h`) of the snapshot's services, regions and
            source kinds whose key the snapshot does not list.
        REPLACED (ClassVar[str]): Replaces the price of the archived rows of the snapshot's source kind starting on
            the day whose fingerprint changed (an earlier read of this very snapshot).
        CHANGED (ClassVar[str]): Splits at the day the archived rows whose fingerprint changed.
        NEW (ClassVar[str]): Inserts the keys without row on the day.
        STALE (ClassVar[str]): Removes the archived rows of the snapshot's services, regions and source kinds
            starting on the day whose key the snapshot no longer lists (an earlier read of this very snapshot).
        MISSING (ClassVar[str]): Ends at the day the archived rows the snapshot no longer lists.
        JOINED (ClassVar[str]): Joins two rows of a key meeting with the same fingerprint, the first one starting
            or ending on the day (`{side}`).
        CLEAR (ClassVar[str]): Removes the snapshot from the staging table.
        LIVE_START (ClassVar[str]): The earliest start of a crawled row of a provider.
        END (ClassVar[str]): Ends at a day the archived rows of a source still open then.
        database (Database): The open database.
        table (Table): The table with history.
        stage (Table): Its staging table, where the snapshot was copied.
        columns (List[str]): The price columns copied from the staging table.
        logger (Logger): The merge logger.

    Notes:
        - Backfilled rows are always closed: each spans from its snapshot day to the next change, the next row of
          its key, or the first live crawl of the provider. The live merge only touches current rows, so it never
          meets them.
        - The snapshots can come in any order. A key whose archived row covering the day has the same fingerprint
          is left as it is. One with another fingerprint splits that row at the day. A key without row covering the
          day gets a row up to the next row of its key.
        - With `whole`, the archived rows of the snapshot's services and regions the snapshot no longer lists end
          at its day (delisted), only those of the snapshot's own source kind: a capture of a page never ends the
          rows of an official price list.
        - A snapshot read between two snapshots already merged (`until`, the day of the next one of its services and
          regions) changes the history only up to that day: a split or delisted row resumes there, as the next
          snapshot saw it, and a new key ends there at the latest. Two rows of a key that meet with the same
          fingerprint become one, whether the first or the second one starts on the day.
        - A snapshot read again (after a parser fix) gives the history a first read of it would give. A row of its
          source kind starting on its day comes from its earlier read: one whose fingerprint changed takes the
          snapshot's price in place (its `compare_key` cleared, as on a new row), and, with `whole`, one whose key
          the snapshot no longer lists is removed. Beyond `until`, such a row keeps its old price from that day,
          as the next snapshot saw it. A row a person edited is never replaced nor removed.
        - The statements run in this order: the rows starting on the day are replaced, those covering it from
          before are split, the new keys are inserted, the unlisted rows are removed (starting on the day) or
          ended (covering it), then the rows are joined forward, then backward (a row the forward join extended
          can still meet its predecessor). Each one reads rows the others leave alone (starting on the day, or
          before), so their order changes no result but the joins. Archived rows are always closed, so the
          partial unique index of the current rows (`ux_service_prices_current`) never meets them.
        - A replaced row counts as one row ended and one inserted, a removed one as one ended.
        - The comparisons run in the database: a snapshot of a million prices never sits in memory.
        - Every statement is a class attribute, a template of the table names (`{table}`, `{stage}`, `{snapshot}`)
          and of the price columns (`{names}`, and `{picked}` and `{kept}` prefixed by the snapshot and the table).
    """

    LOCK_KIND: ClassVar[int] = 7
    SNAPSHOT: ClassVar[str] = "history_snapshot"
    LOCK: ClassVar[str] = "SELECT pg_advisory_xact_lock(:kind, :key)"
    ARCHIVED: ClassVar[str] = "h.provider = :provider AND h.source_kind = ANY(:kinds)"
    UNTIL: ClassVar[str] = "CAST(:until AS timestamptz)"
    COPY: ClassVar[str] = (
        "CREATE TEMPORARY TABLE {snapshot} ON COMMIT DROP AS SELECT DISTINCT ON (sku_key) {names} "
        "FROM {stage} WHERE run_id = :run AND provider = :provider ORDER BY sku_key, id DESC"
    )
    INDEX: ClassVar[str] = "CREATE INDEX ON {snapshot} (sku_key)"
    RESUMED: ClassVar[str] = (
        "resumed AS (INSERT INTO {table} ({names}, valid_from, valid_to) SELECT {kept}, " + UNTIL + ", old.old_end "
        "FROM {table} AS t JOIN old ON old.id = t.id WHERE " + UNTIL + " < old.old_end)"
    )
    UNLISTED: ClassVar[str] = (
        "EXISTS (SELECT 1 FROM {snapshot} AS s WHERE s.service = h.service AND s.region = h.region "
        "AND s.source_kind = h.source_kind) AND NOT EXISTS (SELECT 1 FROM {snapshot} AS s WHERE s.sku_key = h.sku_key)"
    )
    REPLACED: ClassVar[str] = (
        "WITH old AS (SELECT h.id, h.sku_key, h.valid_to AS old_end FROM {table} AS h "
        "JOIN {snapshot} AS s ON s.sku_key = h.sku_key WHERE " + ARCHIVED + " AND h.source_kind = s.source_kind "
        "AND h.valid_from = :day AND h.valid_to > :day AND NOT h.edited AND h.fingerprint <> s.fingerprint), "
        + RESUMED
        + " UPDATE {table} AS t SET ({names}, valid_to, compare_key) = ({picked}, least(old.old_end, "
        + UNTIL
        + "), NULL) FROM old JOIN {snapshot} AS s ON s.sku_key = old.sku_key WHERE t.id = old.id"
    )
    CHANGED: ClassVar[str] = (
        "WITH old AS (SELECT h.id, h.sku_key, h.valid_to AS old_end FROM {table} AS h "
        "JOIN {snapshot} AS s ON s.sku_key = h.sku_key WHERE " + ARCHIVED + " "
        "AND h.valid_from < :day AND h.valid_to > :day AND h.fingerprint <> s.fingerprint), "
        + RESUMED
        + ", closed AS (UPDATE {table} AS t SET valid_to = :day FROM old WHERE t.id = old.id "
        "RETURNING old.sku_key, old.old_end) "
        "INSERT INTO {table} ({names}, valid_from, valid_to) SELECT {picked}, :day, "
        "least(closed.old_end, " + UNTIL + ") FROM {snapshot} AS s JOIN closed ON closed.sku_key = s.sku_key"
    )
    NEW: ClassVar[str] = (
        "INSERT INTO {table} ({names}, valid_from, valid_to) SELECT {picked}, :day, "
        "least(coalesce((SELECT min(t.valid_from) FROM {table} AS t WHERE t.provider = :provider "
        "AND t.sku_key = s.sku_key AND t.valid_from > :day), :live), " + UNTIL + ") FROM {snapshot} AS s "
        "WHERE NOT EXISTS (SELECT 1 FROM {table} AS h WHERE h.provider = :provider "
        "AND h.sku_key = s.sku_key AND h.valid_from <= :day AND (h.valid_to IS NULL OR h.valid_to > :day))"
    )
    STALE: ClassVar[str] = (
        "WITH old AS (SELECT h.id, h.valid_to AS old_end FROM {table} AS h WHERE " + ARCHIVED + " "
        "AND h.valid_from = :day AND h.valid_to > :day AND NOT h.edited AND "
        + UNLISTED
        + "), "
        + RESUMED
        + " DELETE FROM {table} AS t USING old WHERE t.id = old.id"
    )
    MISSING: ClassVar[str] = (
        "WITH old AS (SELECT h.id, h.valid_to AS old_end FROM {table} AS h WHERE " + ARCHIVED + " "
        "AND h.valid_from < :day AND h.valid_to > :day AND "
        + UNLISTED
        + "), "
        + RESUMED
        + " UPDATE {table} AS t SET valid_to = :day FROM old WHERE t.id = old.id"
    )
    JOINED: ClassVar[str] = (
        "WITH pair AS (SELECT a.id AS first, b.id AS second, b.valid_to AS second_end FROM {table} AS a "
        "JOIN {table} AS b ON b.provider = a.provider AND b.sku_key = a.sku_key "
        "AND b.valid_from = a.valid_to AND b.fingerprint = a.fingerprint AND b.source_kind = a.source_kind "
        "WHERE a.provider = :provider AND a.{side} = :day AND a.source_kind = ANY(:kinds) "
        "AND a.sku_key IN (SELECT sku_key FROM {snapshot})), "
        "gone AS (DELETE FROM {table} AS t USING pair WHERE t.id = pair.second "
        "RETURNING pair.first, pair.second_end) "
        "UPDATE {table} AS t SET valid_to = gone.second_end FROM gone WHERE t.id = gone.first"
    )
    CLEAR: ClassVar[str] = "DELETE FROM {stage} WHERE run_id = :run"
    LIVE_START: ClassVar[str] = (
        "SELECT min(valid_from) FROM {table} WHERE provider = :provider AND source_kind <> ALL(:kinds)"
    )
    END: ClassVar[str] = (
        "UPDATE {table} SET valid_to = :day WHERE provider = :provider AND source_kind = :kind "
        "AND service = :service AND valid_from < :day AND valid_to > :day"
    )

    def __init__(
        self, database: Database, table: Table, stage: Table, columns: Sequence[str], logger: Optional[Logger] = None
    ) -> None:
        """Initialize the merge.

        Args:
            database (Database): The open database.
            table (Table): The table with history.
            stage (Table): Its staging table.
            columns (Sequence[str]): The price columns copied from the staging table.
            logger (Optional[Logger]): The merge logger.
        """
        self.logger = logger if logger else getLogger(__name__)
        self.database = database
        self.table = table
        self.stage = stage
        self.columns = list(columns)

    ############################
    # Internal Helpers Methods #
    ############################

    def _lock_key(self, provider: str) -> int:
        """Get the second key of the advisory lock of a provider, the live merge's.

        Args:
            provider (str): The provider.

        Returns:
            int: The CRC-32 of its name, as a signed 32-bit integer.
        """
        key = zlib.crc32(provider.encode("utf-8"))
        return key - (1 << 32) if key >= 1 << 31 else key

    def _statements(self) -> HistoryStatements:
        """Write the statements of a snapshot merge.

        Returns:
            HistoryStatements: The statements, by step.
        """
        table, stage, snapshot = self.table.name, self.stage.name, self.SNAPSHOT
        names = ", ".join(self.columns)
        picked = ", ".join(f"s.{name}" for name in self.columns)
        kept = ", ".join(f"t.{name}" for name in self.columns)
        return HistoryStatements(
            snapshot=self.COPY.format(snapshot=snapshot, names=names, stage=stage),
            index=self.INDEX.format(snapshot=snapshot),
            replaced=self.REPLACED.format(table=table, snapshot=snapshot, names=names, kept=kept, picked=picked),
            changed=self.CHANGED.format(table=table, snapshot=snapshot, names=names, kept=kept, picked=picked),
            new=self.NEW.format(table=table, snapshot=snapshot, names=names, picked=picked),
            stale=self.STALE.format(table=table, snapshot=snapshot, names=names, kept=kept),
            missing=self.MISSING.format(table=table, snapshot=snapshot, names=names, kept=kept),
            joined=self.JOINED.format(table=table, snapshot=snapshot, side="valid_from"),
            rejoined=self.JOINED.format(table=table, snapshot=snapshot, side="valid_to"),
            clear=self.CLEAR.format(stage=stage),
        )

    ############################
    # Publicly Exposed Methods #
    ############################

    async def live_start(self, provider: str, kinds: Sequence[str]) -> Optional[datetime]:
        """Find when the live crawls of a provider started: where the backfilled history must end.

        Args:
            provider (str): The provider.
            kinds (Sequence[str]): The source kinds of the backfilled rows, left out.

        Returns:
            Optional[datetime]: The earliest start of a crawled row, `None` when the provider was never crawled.

        Raises:
            StorageReadError: If it cannot be read.
        """
        statement = text(self.LIVE_START.format(table=self.table.name))
        try:
            async with self.database.connect() as connection:
                start = (
                    await connection.execute(statement, LiveStartParameters(provider=provider, kinds=list(kinds)))
                ).scalar()
        except SQLAlchemyError as e:
            self.logger.error("The live start of the prices of %s cannot be read: %s", provider, e)
            raise StorageReadError("service prices", str(e)) from e
        if start is None:
            self.logger.warning("The prices of %s were never crawled: the backfill ends today.", provider)
        return start if isinstance(start, datetime) else None

    async def end(self, provider: str, kind: str, service: str, day: datetime) -> int:
        """End at a day the archived rows of a source still open then (a source read only up to that day).

        Args:
            provider (str): The provider.
            kind (str): The source kind of the rows.
            service (str): The service of the rows.
            day (datetime): The day they end.

        Returns:
            int: The rows ended.

        Raises:
            StorageWriteError: If they cannot be ended.
        """
        statement = text(self.END.format(table=self.table.name))
        parameters = EndParameters(provider=provider, kind=kind, service=service, day=day)
        try:
            async with self.database.connect() as connection, connection.begin():
                await connection.execute(
                    text(self.LOCK),
                    AdvisoryLockParameters(kind=self.LOCK_KIND, key=self._lock_key(provider)),
                )
                ended = (await connection.execute(statement, parameters)).rowcount
        except SQLAlchemyError as e:
            self.logger.error("The %s rows of %s cannot be ended: %s", service, provider, e)
            raise StorageWriteError("service price history", str(e)) from e
        self.logger.info("%d archived %s rows of %s ended on %s.", ended, service, provider, day.date().isoformat())
        return ended

    async def merge(
        self,
        run_id: str,
        provider: str,
        day: datetime,
        kinds: Sequence[str],
        live: datetime,
        whole: bool,
        until: Optional[datetime] = None,
    ) -> Tuple[int, int]:
        """Merge the staged snapshot of a day into the history, then remove it from the staging table.

        Args:
            run_id (str): The snapshot, as staged.
            provider (str): Its provider.
            day (datetime): When the snapshot applied (a version's effective start, a capture's time).
            kinds (Sequence[str]): The source kinds of the backfilled rows (`archive`, `wayback`, `dataset`).
            live (datetime): When the live crawls started: no backfilled row goes beyond.
            whole (bool): Whether the snapshot lists every price of its services and regions (the archived rows it
                no longer lists then end at its day, and those starting on its day are removed).
            until (Optional[datetime]): The day of the next snapshot of its services and regions already merged,
                `None` when none is: the snapshot changes the history only up to that day.

        Returns:
            Tuple[int, int]: The archived rows ended (changed, delisted, replaced or removed), then the rows inserted
                (changed, new or replaced): a replaced row counts once in each, a removed one as ended.

        Raises:
            StorageWriteError: If the snapshot cannot be merged.
        """
        statements = self._statements()
        if until is not None and until <= day:
            self.logger.warning(
                "The next %s snapshot %s is not after %s: the merge is not bounded.", provider, until, day
            )
            until = None
        parameters = SnapshotParameters(
            run=run_id, provider=provider, day=day, kinds=list(kinds), live=live, until=until
        )
        if day >= live:
            self.logger.warning("The %s snapshot of %s is not before the live crawls: skipped.", provider, day)
            async with self.database.connect() as connection, connection.begin():
                await connection.execute(text(statements.clear), parameters)
            return 0, 0
        try:
            async with self.database.connect() as connection, connection.begin():
                await connection.execute(
                    text(self.LOCK),
                    AdvisoryLockParameters(kind=self.LOCK_KIND, key=self._lock_key(provider)),
                )
                await connection.execute(text(statements.snapshot), parameters)
                await connection.execute(text(statements.index))
                replaced = (await connection.execute(text(statements.replaced), parameters)).rowcount
                changed = (await connection.execute(text(statements.changed), parameters)).rowcount
                inserted = (await connection.execute(text(statements.new), parameters)).rowcount
                removed = (await connection.execute(text(statements.stale), parameters)).rowcount if whole else 0
                ended = (await connection.execute(text(statements.missing), parameters)).rowcount if whole else 0
                joined = (await connection.execute(text(statements.joined), parameters)).rowcount
                joined += (await connection.execute(text(statements.rejoined), parameters)).rowcount
                await connection.execute(text(statements.clear), parameters)
        except SQLAlchemyError as e:
            self.logger.error("The %s snapshot of %s cannot be merged: %s", provider, day, e)
            raise StorageWriteError("service price history", str(e)) from e
        self.logger.info(
            "%s snapshot of %s merged: %d changed, %d replaced, %d new, %d delisted, %d removed, %d joined.",
            provider,
            day.date().isoformat(),
            changed,
            replaced,
            inserted,
            ended,
            removed,
            joined,
        )
        return changed + replaced + ended + removed, changed + replaced + inserted
