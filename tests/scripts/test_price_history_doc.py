from __future__ import annotations

from pathlib import Path

from conf import PRICE_HISTORY_DOC_PATH
from scripts.docs.render_price_history_doc import PriceHistoryDocWriter


def test_the_document_is_up_to_date_with_the_survey() -> None:
    assert PriceHistoryDocWriter().parse(["--check"]) == 0


def test_every_block_has_its_markers() -> None:
    assert PriceHistoryDocWriter().missing(PRICE_HISTORY_DOC_PATH.read_text(encoding="utf-8")) == []


def test_a_document_without_its_markers_fails_the_check(tmp_path: Path) -> None:
    document = tmp_path / "history.md"
    document.write_text("<!-- archive:stamp:start -->\nold\n<!-- archive:stamp:end -->\n", encoding="utf-8")

    assert PriceHistoryDocWriter().parse(["--check", "--output", str(document)]) == 1
