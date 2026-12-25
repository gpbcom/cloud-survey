"""Spot and commitment models: the spot and committed-use prices of Azure and Google Cloud stored as such.

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-30 18:00:00.000000
"""

from __future__ import annotations

# Standard Library Imports.
from logging import Logger, getLogger
from typing import Dict, Final, List, Optional, Sequence, Tuple, Union

# Third Party Imports.
import orjson
import sqlalchemy as sa
from alembic import op
from pydantic import ValidationError
from sqlalchemy.engine import Connection

# First Party Imports.
from models.cloud.enums import CloudProvider, PriceModel, PriceSourceKind, PriceTerm
from models.cloud.prices.facts.service_price import ServicePrice
from models.cloud.prices.price_field_check import RawValue
from models.storage.enums import StorageTable
from storage.repositories.prices.price_records import PriceRecords

revision: str = "0032"
down_revision: Optional[str] = "0031"
branch_labels: Optional[Union[str, Sequence[str]]] = None
depends_on: Optional[Union[str, Sequence[str]]] = None

type Rule = Tuple[CloudProvider, str, str, str]
type Relabel = Tuple[int, str, str, str]

BATCH = 5000
TABLES: Tuple[StorageTable, ...] = (StorageTable.SERVICE_PRICES, StorageTable.SERVICE_PRICE_STAGE)
COLUMNS: List[str] = PriceRecords.PRICE_COLUMNS[:-1]
# The JSON column, read as text and parsed, not compared.
ATTRIBUTES_COLUMN: Final[str] = "attributes"
PAGE_KINDS = ", ".join(
    f"'{kind.value}'"
    for kind in (
        PriceSourceKind.PAGE,
        PriceSourceKind.WAYBACK,
        PriceSourceKind.COMMONCRAWL,
        PriceSourceKind.DOCS,
        PriceSourceKind.DOCUMENT,
    )
)
ON_DEMAND = f"'{PriceModel.ON_DEMAND.value}'"
SPOT = f"'{PriceModel.SPOT.value}'"
COMMITMENT = f"'{PriceModel.COMMITMENT.value}'"
NO_TERM = f"'{PriceTerm.NONE.value}'"
AZURE_SPOT = "(attributes ->> 'skuName' LIKE '% Spot' OR attributes ->> 'skuName' LIKE '%Low Priority%')"
GCP_COMMITMENT = r"(attributes ->> 'description' ~ '^((Prepay|Postpay) )?Commitment( v1:|:| - )')"
GCP_SPOT = r"(attributes ->> 'description' ~* '\m(spot|preemptible)\M')"
GCP_TERM = (
    r"CASE substring(attributes ->> 'description' from '(?i)\m([0-9]+)[ -]years?\M') "
    f"WHEN '1' THEN '{PriceTerm.ONE_YEAR.value}' WHEN '3' THEN '{PriceTerm.THREE_YEARS.value}' "
    f"WHEN '5' THEN '{PriceTerm.FIVE_YEARS.value}' ELSE {NO_TERM} END"
)
UPGRADE: Tuple[Rule, ...] = (
    (CloudProvider.AZURE, f"model = {ON_DEMAND} AND {AZURE_SPOT}", SPOT, "term"),
    (
        CloudProvider.GCP,
        f"model = {ON_DEMAND} AND ({GCP_COMMITMENT} OR {GCP_SPOT})",
        f"CASE WHEN {GCP_COMMITMENT} THEN {COMMITMENT} ELSE {SPOT} END",
        f"CASE WHEN {GCP_COMMITMENT} THEN {GCP_TERM} ELSE term END",
    ),
)
DOWNGRADE: Tuple[Rule, ...] = (
    (CloudProvider.AZURE, f"model = {SPOT} AND {AZURE_SPOT}", ON_DEMAND, "term"),
    (
        CloudProvider.GCP,
        f"((model = {COMMITMENT} AND {GCP_COMMITMENT}) OR (model = {SPOT} AND {GCP_SPOT}))",
        ON_DEMAND,
        NO_TERM,
    ),
)
SELECT_IDS = "SELECT id FROM {table} WHERE provider = :provider AND {where} ORDER BY id"
SELECT_ROWS = (
    "SELECT id, {columns}, attributes::text AS attributes_text, fingerprint, {model} AS new_model, "
    "{term} AS new_term FROM {table} WHERE id = ANY(CAST(:ids AS bigint[]))"
)
UPDATE_ROWS = (
    "UPDATE {table} AS t SET model = u.model, term = u.term, fingerprint = u.fingerprint{key} "
    "FROM unnest(CAST(:ids AS bigint[]), CAST(:models AS text[]), CAST(:terms AS text[]), "
    "CAST(:fingerprints AS text[])) AS u(id, model, term, fingerprint) WHERE t.id = u.id"
)
CLEARED_KEY = (
    ", compare_key = CASE WHEN t.valid_to IS NULL AND t.source_kind NOT IN (" + PAGE_KINDS + ") "
    "THEN NULL ELSE t.compare_key END"
)


def fingerprint(records: PriceRecords, values: Dict[str, RawValue]) -> Optional[str]:
    """Hash a stored price the way the price writer hashes the price a crawl reads.

    Args:
        records (PriceRecords): The price writer's hashing.
        values (Dict[str, RawValue]): The values of the price's columns, as stored (the attributes as an object).

    Returns:
        Optional[str]: Its fingerprint, `None` when the stored values are no longer a valid price.
    """
    try:
        price = ServicePrice.model_validate(values)
    except ValidationError as e:
        records.logger.debug("The stored price %s is not valid: %s", values.get("sku_key"), e.errors()[0]["msg"])
        return None
    return records.price_fingerprint(price)


def relabelled(records: PriceRecords, values: Dict[str, RawValue], stored: str, model: str, term: str) -> str:
    """Get the fingerprint of a stored price once relabelled, the next crawl reading it unchanged.

    Args:
        records (PriceRecords): The price writer's hashing.
        values (Dict[str, RawValue]): The values of the price's columns, as stored.
        stored (str): Its stored fingerprint.
        model (str): Its new pricing model.
        term (str): Its new commitment term.

    Returns:
        str: The fingerprint of the relabelled price, or the stored one when hashing the stored values does not give
            it back (a value the database rounded, a price no longer valid): the next crawl then replaces it once.
    """
    if fingerprint(records, values) != stored:
        return stored
    return fingerprint(records, {**values, "model": model, "term": term}) or stored


def _relabels(rows: Sequence[sa.RowMapping], records: PriceRecords) -> Tuple[List[Relabel], int]:
    """Compute the new model, term and fingerprint of a batch of stored prices.

    Args:
        rows (Sequence[sa.RowMapping]): The prices, their columns, stored fingerprint, new model and new term.
        records (PriceRecords): The price writer's hashing.

    Returns:
        Tuple[List[Relabel], int]: The id, model, term and fingerprint of each price, and how many kept their stored
            fingerprint (not given back by their stored values).
    """
    relabels: List[Relabel] = []
    kept = 0
    for row in rows:
        values: Dict[str, RawValue] = {name: row[name] for name in COLUMNS if name != ATTRIBUTES_COLUMN}
        values["attributes"] = orjson.loads(row["attributes_text"])
        new = relabelled(records, values, row["fingerprint"], row["new_model"], row["new_term"])
        kept += new == row["fingerprint"]
        relabels.append((row["id"], row["new_model"], row["new_term"], new))
    return relabels, kept


def _apply(bind: Connection, table: StorageTable, rules: Tuple[Rule, ...], logger: Logger) -> int:
    """Relabel the prices of a table that the rules match, with their fingerprints.

    Args:
        bind (Connection): The migration connection.
        table (StorageTable): The prices table, or its staging table.
        rules (Tuple[Rule, ...]): The provider, the rows matched, their new model and their new term, of each rule.
        logger (Logger): The migration logger.

    Returns:
        int: The prices relabelled.
    """
    records = PriceRecords(logger)
    current = table is StorageTable.SERVICE_PRICES
    columns = ", ".join(name for name in COLUMNS if name != ATTRIBUTES_COLUMN)
    total = 0
    for provider, where, model, term in rules:
        found = bind.execute(sa.text(SELECT_IDS.format(table=table.value, where=where)), {"provider": provider.value})
        ids = [int(row[0]) for row in found]
        logger.info("%d %s prices of %s to relabel.", len(ids), table.value, provider.value)
        unverified = 0
        for start in range(0, len(ids), BATCH):
            chunk = ids[start : start + BATCH]
            select = SELECT_ROWS.format(columns=columns, model=model, term=term, table=table.value)
            rows = bind.execute(sa.text(select), {"ids": chunk}).mappings().all()
            relabels, kept = _relabels(rows, records)
            unverified += kept
            bind.execute(
                sa.text(UPDATE_ROWS.format(table=table.value, key=CLEARED_KEY if current else "")),
                {
                    "ids": [relabel[0] for relabel in relabels],
                    "models": [relabel[1] for relabel in relabels],
                    "terms": [relabel[2] for relabel in relabels],
                    "fingerprints": [relabel[3] for relabel in relabels],
                },
            )
            logger.debug("%d %s prices of %s relabelled.", start + len(chunk), table.value, provider.value)
        if unverified:
            logger.warning(
                "%d %s prices of %s keep their fingerprint (their stored values do not give it back): the next "
                "crawl replaces them once.",
                unverified,
                table.value,
                provider.value,
            )
        total += len(ids)
    return total


def upgrade() -> None:
    """Apply the migration.

    Notes:
        - Azure: a Retail Prices meter whose SKU name ends with ` Spot` or holds `Low Priority` (the former name of
          the spot virtual machines) is a spot price.
        - Google Cloud: a SKU described as a commitment (`Commitment v1: ...`, `Commitment: ...`, `Commitment - 3
          years - dollar based ...`, `Prepay Commitment - ...`, not the `Commitment fee for domain ...` monthly fees)
          is a commitment, its term read from its description (`for 1 Year`, `3 years`), else a SKU described as
          spot or preemptible is a spot price. The unit stays per hour, as the SKU is priced.
        - Every row is relabelled, the closed ones included, in the prices and their staging table. The fingerprint
          (a hash of the fields, the model and term included) is computed again, so the next crawl, reading the same
          prices with their new model, closes none of them. The comparison key of a current API price is cleared:
          it names its model, and the next price crawl (or `CRAWLER_SOURCE=price-compare-keys`) writes it again.
    """
    logger = getLogger(__name__)
    bind = op.get_bind()
    for table in TABLES:
        relabelled_rows = _apply(bind, table, UPGRADE, logger)
        logger.info("%d %s prices relabelled as spot or commitment.", relabelled_rows, table.value)


def downgrade() -> None:
    """Revert the migration.

    Notes:
        The Azure and Google Cloud spot and commitment prices go back to on demand, without term. The AWS spot
        prices are not touched: the AWS price crawl of the previous revision no longer reads their source.
    """
    logger = getLogger(__name__)
    bind = op.get_bind()
    for table in TABLES:
        reverted = _apply(bind, table, DOWNGRADE, logger)
        logger.warning("%d %s spot and commitment prices put back on demand.", reverted, table.value)
