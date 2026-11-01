from __future__ import annotations

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider
from models.niches.config.niche_config import NicheConfig
from models.niches.help.niche_help import NicheHelp
from models.niches.niche_query import NicheQuery
from models.niches.niche_report import NicheReport
from models.niches.results.pair_overlap import PairOverlap
from models.niches.results.provider_breadth import ProviderBreadth


def test_a_pair_of_one_provider_is_rejected() -> None:
    with pytest.raises(ValidationError, match="two different providers"):
        NicheConfig.model_validate({"pairs": [{"provider": "amazon-web-services", "rival": "amazon-web-services"}]})


def test_a_pair_listed_twice_is_rejected() -> None:
    pair = {"provider": "amazon-web-services", "rival": "microsoft-azure"}

    with pytest.raises(ValidationError, match="listed twice"):
        NicheConfig.model_validate({"pairs": [pair, pair]})


def test_document_years_must_increase() -> None:
    with pytest.raises(ValidationError, match="strictly increasing"):
        NicheConfig.model_validate({"doc_years": [2016, 2014]})


def test_a_provider_listed_twice_in_the_focus_is_rejected() -> None:
    with pytest.raises(ValidationError, match="listed twice"):
        NicheConfig.model_validate({"focus": ["amazon-web-services", "amazon-web-services"]})


def test_a_provider_without_label_is_named_by_its_key() -> None:
    config = NicheConfig.model_validate({"labels": {"amazon-web-services": "AWS"}})

    assert config.label(CloudProvider.AWS) == "AWS"
    assert config.label(CloudProvider.AZURE) == "microsoft-azure"


def test_the_query_keeps_each_provider_once() -> None:
    query = NicheQuery.model_validate({"providers": ["amazon-web-services", "amazon-web-services"]})

    assert query.providers == [CloudProvider.AWS]


def test_a_help_key_explained_twice_is_rejected() -> None:
    entry = {"key": "run", "title": "Run", "text": "Run it."}

    with pytest.raises(ValidationError, match="listed twice"):
        NicheHelp.model_validate({"controls": [entry, entry]})


def test_the_report_finds_a_breadth_and_an_overlap() -> None:
    report = NicheReport(
        query=NicheQuery(),
        breadths=[
            ProviderBreadth(
                provider=CloudProvider.AWS, year=2020, products=20, occupied=3, breadth=2.5, standardized=0.5
            )
        ],
        overlaps=[PairOverlap(provider=CloudProvider.AWS, rival=CloudProvider.AZURE, year=2020, alpha=0.8, pianka=0.7)],
    )

    assert report.breadth(CloudProvider.AWS, 2020) is not None
    assert report.breadth(CloudProvider.AWS, 2021) is None
    assert report.overlap(CloudProvider.AWS, CloudProvider.AZURE, 2020) is not None
    assert report.overlap(CloudProvider.AZURE, CloudProvider.AWS, 2020) is None
