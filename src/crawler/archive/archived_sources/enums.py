from __future__ import annotations

# Standard Library Imports.
from enum import StrEnum, unique


@unique
class ArchivedSourceMeta(StrEnum):
    """Enums representing the request meta of the replays of archived price sources, and its values.

    Attributes:
        KIND (str): What the target of a capture holds (`ArchiveKind`): a `source` is replayed, a `page` read by
            the page reader.
        CHAIN (str): The capture of the source a page was reached from (its replay waits for every such page).
        LIVE_META (str): The meta of the live crawler's request of a page a capture leads to.
        CALLBACK (str): The name of the live crawler's method reading such a page.
        FOLLOW (str): The stage of a page a capture leads to.
    """

    KIND = "archived_kind"
    CHAIN = "archived_chain"
    LIVE_META = "archived_live_meta"
    CALLBACK = "archived_callback"
    FOLLOW = "follow"
