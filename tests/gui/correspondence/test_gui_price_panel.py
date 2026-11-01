from __future__ import annotations

from decimal import Decimal
from typing import Dict

import pytest
from PyQt6.QtCore import QItemSelectionModel
from PyQt6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot
from sqlalchemy import text

from conftest import build_product, seed_catalogue
from gui.charts.sections.chart_state_store import ChartStateStore
from gui.correspondence.correspondence_view import CorrespondenceView
from gui.correspondence.prices.price_panel import PricePanel
from gui.storage_bridge.storage_loop import StorageLoop
from gui.taxonomy.taxonomy_cache import TaxonomyCache
from gui.theme import Theme
from models.cloud.enums import CloudProvider, FreeTierKind, PriceSourceKind, PriceTerm, PriceUnit
from models.cloud.prices.stored.stored_free_tier import StoredFreeTier
from models.cloud.prices.stored.stored_price import StoredPrice
from models.configuration.llm.llm_settings import LLMSettings
from models.correspondence.llm.concept_answer import ConceptAnswer
from models.correspondence.rows.concept_member import ConceptMember
from storage.storage import Storage

pytestmark = pytest.mark.db

AWS, AZURE = CloudProvider.AWS, CloudProvider.AZURE


def price(provider: CloudProvider, product_id: int, sku: str, region: str, amount: str) -> StoredPrice:
    return StoredPrice(
        provider=provider,
        product_id=product_id,
        sku_key=sku,
        service="Kubernetes Service",
        region=region,
        unit=PriceUnit.HOUR,
        unit_raw="Hrs",
        price=Decimal(amount),
        currency="USD",
        source_url="https://pricing.example/k8s",
        source_kind=PriceSourceKind.API,
        fingerprint="f",
    )


async def priced(storage: Storage) -> Dict[str, int]:
    await storage.seeder.seed()
    for provider, names in ((AWS, ["EKS"]), (AZURE, ["AKS"])):
        await seed_catalogue(storage, provider, [build_product(name) for name in names])
    async with storage.database.connect() as connection, connection.begin():
        await connection.execute(text("UPDATE products SET service_categories = ARRAY['kubernetes']"))
        ids = {
            str(name): int(row_id)
            for row_id, name in (await connection.execute(text("SELECT id, name FROM products"))).all()
        }
    answer = ConceptAnswer.model_validate(
        {"name": "Managed Kubernetes", "members": [{"id": product_id} for product_id in ids.values()]}
    )
    await storage.correspondences.apply_answer("kubernetes", [answer], list(ids.values()))
    for sku, region, amount in (("eks-use1", "us-east-1", "0.10"), ("eks-euw1", "eu-west-1", "0.12")):
        await storage.prices.create(price(AWS, ids["EKS"], sku, region, amount))
    await storage.prices.create(price(AZURE, ids["AKS"], "aks-weu", "westeurope", "0.09"))
    await storage.free_tiers.create(
        StoredFreeTier(
            provider=AWS,
            free_key="eks-free",
            service="Kubernetes Service",
            kind=FreeTierKind.TRIAL_MONTHS,
            source_url="https://aws.example/free",
            source_kind=PriceSourceKind.PAGE,
            fingerprint="f",
        )
    )
    return ids


@pytest.fixture
def panel(qtbot: QtBot, gui_loop: StorageLoop) -> PricePanel:
    widget = PricePanel(Theme(), gui_loop, QLabel("Concept details"), ChartStateStore())
    qtbot.addWidget(widget)
    return widget


async def test_a_service_shows_its_prices_history_and_free_tiers(
    storage: Storage, panel: PricePanel, qtbot: QtBot
) -> None:
    ids = await priced(storage)

    panel.show_service(ConceptMember(product_id=ids["EKS"], provider=AWS, name="EKS"))

    qtbot.waitUntil(lambda: panel.prices.model.rowCount() == 2, timeout=10_000)
    qtbot.waitUntil(lambda: panel.free_tiers.model.rowCount() == 1, timeout=10_000)
    assert panel.prices.pager.label.text() == "Rows 1\u20132 of 2"
    region_box = panel.prices.filter_bar.boxes["region"] if panel.prices.filter_bar is not None else None
    assert region_box is not None
    assert [region_box.itemText(index) for index in range(1, region_box.count())] == ["eu-west-1", "us-east-1"]
    assert panel.free_tiers.fixed == {"provider": [AWS.value], "service": ["EKS", "Kubernetes Service"]}
    assert panel.prices.defaults["product_id"] == ids["EKS"]
    qtbot.waitUntil(lambda: panel.history.caption.text().startswith("EKS"), timeout=10_000)

    selection = panel.prices.view.selectionModel()
    assert selection is not None
    selection.select(
        panel.prices.model.index(0, 0),
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )

    qtbot.waitUntil(lambda: "0 changes since" in panel.history.caption.text(), timeout=10_000)
    assert len(panel.history.chart.values) == 1


async def test_a_concept_compares_its_unit_prices_and_free_offers(
    storage: Storage, panel: PricePanel, qtbot: QtBot
) -> None:
    ids = await priced(storage)
    await storage.prices.create(price(AWS, ids["EKS"], "eks-free", "us-east-1", "0"))
    async with storage.database.connect() as connection:
        concept_id = int((await connection.execute(text("SELECT id FROM service_concepts"))).scalar_one())
    row = await storage.correspondences.read(concept_id)
    assert row is not None

    panel.show_concept(row)

    qtbot.waitUntil(lambda: panel.unit_prices.table.rowCount() == 2, timeout=10_000)
    assert panel.unit_prices.caption.text().startswith("Managed Kubernetes: 2 services priced")
    qtbot.waitUntil(lambda: panel.atlas.table.rowCount() == 1, timeout=10_000)
    assert panel.atlas.caption.text() == "Managed Kubernetes: 1 free offer at 1 provider."

    panel.show_concept(row, stored=False)

    assert panel.unit_prices.table.rowCount() == 0
    assert "Match with AI" in panel.unit_prices.caption.text()


async def test_the_workload_profiles_are_seeded_then_costed(storage: Storage, panel: PricePanel, qtbot: QtBot) -> None:
    await priced(storage)
    panel.set_providers([AWS, AZURE])

    panel.load()

    qtbot.waitUntil(lambda: panel.workload.profile_box.count() >= 1, timeout=10_000)
    panel.workload.compute()
    qtbot.waitUntil(lambda: panel.workload.quotes.rowCount() == 2, timeout=30_000)
    assert panel.workload.compute_button.isEnabled()
    region_box = panel.workload.region_box
    qtbot.waitUntil(lambda: region_box.count() == 4, timeout=10_000)
    assert [region_box.itemText(index) for index in range(region_box.count())] == [
        "Cheapest region",
        "eu-west-1",
        "us-east-1",
        "westeurope",
    ]

    panel.workload.commitment_box.setCurrentIndex(panel.workload.commitment_box.findData(PriceTerm.ONE_YEAR.value))
    region_box.setEditText("us-east-1")
    panel.workload.compute()

    qtbot.waitUntil(
        lambda: [row["region"] for row in panel.workload.quotes.rows] == ["us-east-1", "us-east-1"], timeout=30_000
    )
    assert all(str(row["options"]).endswith("-1y") for row in panel.workload.quotes.rows)
    assert panel.workload.ITEMS[-3:] == [("Model", "model"), ("Term", "term"), ("No price", "missing")]


async def test_a_clicked_service_pill_fills_the_panel(storage: Storage, gui_loop: StorageLoop, qtbot: QtBot) -> None:
    ids = await priced(storage)
    view = CorrespondenceView(Theme(), gui_loop, TaxonomyCache(gui_loop), llm_settings=LLMSettings())
    qtbot.addWidget(view)
    view.columns.set_columns([AWS, AZURE])
    view.refresh()
    qtbot.waitUntil(lambda: bool(view.concepts), timeout=10_000)

    view.diagram.service_selected.emit(ids["AKS"])

    qtbot.waitUntil(lambda: view.price_panel.prices.model.rowCount() == 1, timeout=10_000)
    assert view.price_panel.member is not None
    assert view.price_panel.member.name == "AKS"
    assert view.details_pane.content is view.price_panel
