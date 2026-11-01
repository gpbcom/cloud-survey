from __future__ import annotations

import pytest
from pydantic import ValidationError

from models.cloud.enums import CloudProvider
from models.ecosystems.config.ecosystem_config import EcosystemConfig
from models.ecosystems.ecosystem_query import EcosystemQuery
from models.ecosystems.ecosystem_report import EcosystemReport
from models.ecosystems.enums import Precedence
from models.ecosystems.help.ecosystem_help import EcosystemHelp
from models.ecosystems.results.category_precedence import CategoryPrecedence
from models.ecosystems.results.encroachment_year import EncroachmentYear
from models.ecosystems.results.publisher_share import PublisherShare


def test_a_pair_of_one_marketplace_is_rejected() -> None:
    with pytest.raises(ValidationError, match="two different marketplaces"):
        EcosystemConfig.model_validate({"pairs": [{"provider": "amazon-web-services", "rival": "amazon-web-services"}]})


def test_a_pair_listed_twice_is_rejected() -> None:
    pair = {"provider": "amazon-web-services", "rival": "microsoft-azure"}

    with pytest.raises(ValidationError, match="listed twice"):
        EcosystemConfig.model_validate({"pairs": [pair, pair]})


def test_a_legal_suffix_must_be_one_lower_case_word() -> None:
    with pytest.raises(ValidationError, match="one lower-case word"):
        EcosystemConfig.model_validate({"legal_suffixes": ["Inc"]})
    with pytest.raises(ValidationError, match="one lower-case word"):
        EcosystemConfig.model_validate({"legal_suffixes": ["co ltd"]})


def test_an_own_publisher_must_be_lower_case() -> None:
    with pytest.raises(ValidationError, match="lower-case name"):
        EcosystemConfig.model_validate({"own_publishers": {"amazon-web-services": ["Amazon"]}})


def test_document_years_must_increase() -> None:
    with pytest.raises(ValidationError, match="strictly increasing"):
        EcosystemConfig.model_validate({"doc_years": [2024, 2023]})


def test_a_platform_listed_twice_is_rejected() -> None:
    with pytest.raises(ValidationError, match="listed twice"):
        EcosystemConfig.model_validate({"platforms": ["amazon-web-services", "amazon-web-services"]})


def test_the_query_keeps_each_provider_once() -> None:
    query = EcosystemQuery.model_validate({"providers": ["amazon-web-services", "amazon-web-services"]})

    assert query.providers == [CloudProvider.AWS]


def test_a_help_key_explained_twice_is_rejected() -> None:
    entry = {"key": "run", "title": "Run", "text": "Run it."}

    with pytest.raises(ValidationError, match="listed twice"):
        EcosystemHelp.model_validate({"controls": [entry, entry]})


def test_the_report_finds_shares_precedences_and_encroachment() -> None:
    aws, azure = CloudProvider.AWS, CloudProvider.AZURE
    report = EcosystemReport(
        query=EcosystemQuery(),
        shares=[
            PublisherShare(provider=aws, rival=azure, publishers=10, shared=2, share=0.2, jaccard=0.1),
            PublisherShare(provider=aws, rival=azure, year=2024, publishers=5, shared=1, share=0.2, jaccard=0.1),
        ],
        precedences=[
            CategoryPrecedence(
                provider=aws, category="database", partners=3, products=1, precedence=Precedence.PARTNERS_ONLY
            )
        ],
        encroachment=[EncroachmentYear(provider=aws, year=2025, launches=4, into_partners=2, share=0.5, held=0.25)],
    )

    today, yearly = report.share(aws, azure), report.share(aws, azure, 2024)
    assert today is not None
    assert yearly is not None
    assert (today.shared, yearly.shared) == (2, 1)
    assert report.share(azure, aws) is None
    assert report.precedence_counts(aws)[Precedence.PARTNERS_ONLY] == 1
    assert sum(report.precedence_counts(azure).values()) == 0
    assert report.encroachment_of(aws, 2025) is not None
    assert report.years() == [2024, 2025]
