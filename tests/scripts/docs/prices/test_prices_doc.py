from __future__ import annotations

from pathlib import Path

from conf import PRICING_DOC_PATH
from scripts.docs.render_prices_doc import PricingDocWriter


def test_the_document_is_up_to_date_with_the_configuration() -> None:
    assert PricingDocWriter().parse(["--check"]) == 0


def test_every_block_has_its_markers() -> None:
    assert PricingDocWriter().missing(PRICING_DOC_PATH.read_text(encoding="utf-8")) == []


def test_a_document_without_its_markers_fails_the_check(tmp_path: Path) -> None:
    document = tmp_path / "prices.md"
    document.write_text("<!-- pricing:scope:start -->\nold\n<!-- pricing:scope:end -->\n", encoding="utf-8")

    assert PricingDocWriter().parse(["--check", "--output", str(document)]) == 1
