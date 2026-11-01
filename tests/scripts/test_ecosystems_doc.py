from __future__ import annotations

from pathlib import Path

from analytics.ecosystems.config_loader import EcosystemConfigLoader
from analytics.ecosystems.doc.ecosystem_doc_renderer import EcosystemDocRenderer
from analytics.ecosystems.ecosystem_analysis import EcosystemAnalysis
from analytics.ecosystems.help_loader import EcosystemHelpLoader
from conf import ECOSYSTEMS_DOC_PATH
from models.cloud.enums import CloudProvider
from models.ecosystems.data.ecosystem_data import EcosystemData
from models.ecosystems.data.marketplace_listing import MarketplaceListing
from models.ecosystems.data.platform_product import PlatformProduct
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.enums import EcosystemCard
from scripts.docs.render_ecosystems_doc import EcosystemDocWriter


def test_the_document_is_up_to_date_with_the_configuration() -> None:
    assert EcosystemDocWriter().parse(["--check"]) == 0


def test_every_card_has_a_block_in_the_document() -> None:
    text = ECOSYSTEMS_DOC_PATH.read_text(encoding="utf-8")

    assert EcosystemDocWriter().missing(text) == []
    assert "<!-- ecosystems:marketplaces:start -->" in text
    for card in EcosystemCard:
        if card is not EcosystemCard.CONTROLS:
            assert f"<!-- ecosystems:{card.value}:start -->" in text


def test_a_document_without_its_markers_fails_the_check(tmp_path: Path) -> None:
    document = tmp_path / "chapter.md"
    document.write_text("<!-- ecosystems:scope:start -->\nold\n<!-- ecosystems:scope:end -->\n", encoding="utf-8")

    assert EcosystemDocWriter().parse(["--check", "--output", str(document)]) == 1


def test_the_renderer_prints_every_block() -> None:
    config = EcosystemConfigLoader().load().model_copy(update={"min_publishers": 1, "doc_years": [2023, 2025]})
    aws, azure = CloudProvider.AWS, CloudProvider.AZURE
    data = EcosystemData(
        listings=[
            MarketplaceListing(provider=provider, publisher=name, year=2023, categories=["database"])
            for provider in (aws, azure)
            for name in ("Acme", "Beta")
        ],
        products=[PlatformProduct(provider=aws, year=2025, categories=["database"])],
    )
    report = EcosystemAnalysis(config).run(EcosystemQuery(), data)
    renderer = EcosystemDocRenderer(config, EcosystemHelpLoader().load())

    for card in EcosystemCard:
        assert renderer.card(card, report).startswith("|")
    assert "AWS → Azure | 100 % (2) | - |" in renderer.series(report)
    assert "| AWS | 2025 | 1 | 1 | 100 % |" in renderer.encroachment(report)
    assert renderer.names()[:3] == ["scope", "run", "marketplaces"]
