# Third Party Imports.
from pydantic import BaseModel, ConfigDict, Field


class HistoryStatements(BaseModel):
    """The statements of a snapshot merge, by step.

    Attributes:
        snapshot (str): Copies the snapshot into a temporary table.
        index (str): Indexes the temporary table.
        replaced (str): Replaces the archived rows starting on the day the snapshot now reads otherwise.
        changed (str): Splits the archived rows the snapshot changed.
        new (str): Inserts the rows the history did not hold.
        stale (str): Removes the archived rows starting on the day the snapshot no longer lists.
        missing (str): Ends the archived rows the snapshot no longer lists.
        joined (str): Joins a row starting on the day to the identical next one.
        rejoined (str): Joins a row ending on the day to the identical one starting then.
        clear (str): Removes the snapshot from the staging table.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    snapshot: str = Field(min_length=1, description="Copies the snapshot into a temporary table.")
    index: str = Field(
        min_length=1,
        description="Indexes the temporary table.",
        examples=["CREATE INDEX ON history_snapshot (sku_key)"],
    )
    replaced: str = Field(min_length=1, description="Replaces the rows starting on the day read otherwise.")
    changed: str = Field(min_length=1, description="Splits the archived rows the snapshot changed.")
    new: str = Field(min_length=1, description="Inserts the rows the history did not hold.")
    stale: str = Field(min_length=1, description="Removes the rows starting on the day no longer listed.")
    missing: str = Field(min_length=1, description="Ends the archived rows the snapshot no longer lists.")
    joined: str = Field(min_length=1, description="Joins a row starting on the day to the identical next one.")
    rejoined: str = Field(min_length=1, description="Joins a row ending on the day to the identical next one.")
    clear: str = Field(
        min_length=1,
        description="Removes the snapshot from the staging table.",
        examples=["DELETE FROM service_price_stage WHERE run_id = :run"],
    )
