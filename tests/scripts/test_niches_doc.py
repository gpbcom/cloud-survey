from __future__ import annotations

from pathlib import Path

from analytics.niches.config_loader import NicheConfigLoader
from analytics.niches.doc.niche_doc_renderer import NicheDocRenderer
from analytics.niches.help_loader import NicheHelpLoader
from analytics.niches.niche_analysis import NicheAnalysis
from conf import NICHES_DOC_PATH
from models.cloud.enums import CloudProvider
from models.niches.data.niche_data import NicheData
from models.niches.data.niche_product import NicheProduct
from models.niches.enums import NicheCard
from models.niches.niche_query import NicheQuery
from scripts.docs.render_niches_doc import NicheDocWriter


def test_the_document_is_up_to_date_with_the_configuration() -> None:
    assert NicheDocWriter().parse(["--check"]) == 0


def test_every_card_has_a_block_in_the_document() -> None:
    text = NICHES_DOC_PATH.read_text(encoding="utf-8")

    assert NicheDocWriter().missing(text) == []
    for card in NicheCard:
        if card is not NicheCard.CONTROLS:
            assert f"<!-- niches:{card.value}:start -->" in text


def test_a_document_without_its_markers_fails_the_check(tmp_path: Path) -> None:
    document = tmp_path / "chapter.md"
    document.write_text("<!-- niches:scope:start -->\nold\n<!-- niches:scope:end -->\n", encoding="utf-8")

    assert NicheDocWriter().parse(["--check", "--output", str(document)]) == 1


def test_the_renderer_prints_every_block() -> None:
    config = NicheConfigLoader().load().model_copy(update={"min_products": 2, "doc_years": [2020, 2021]})
    data = NicheData(
        products=[
            NicheProduct(provider=provider, year=2020, domains=[domain])
            for provider in (CloudProvider.AWS, CloudProvider.AZURE)
            for domain in ("compute", "storage", "compute")
        ],
        domains=["compute", "storage"],
    )
    report = NicheAnalysis(config).run(NicheQuery(), data)
    renderer = NicheDocRenderer(config, NicheHelpLoader().load())

    for card in NicheCard:
        assert renderer.card(card, report).startswith("|")
    assert "AWS ← Azure" in renderer.pairs(report)
    assert "2020" in renderer.market(report)
