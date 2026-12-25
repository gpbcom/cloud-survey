from __future__ import annotations

from datetime import date
from typing import Dict, Optional

import pytest
import yaml
from pydantic import JsonValue, ValidationError

from conf import PRICE_ARCHIVE_PATH, PRICE_ARCHIVE_SURVEY_PATH
from models.archive.config.archive_config import ArchiveConfig
from models.archive.config.archive_target import ArchiveTarget
from models.archive.config.common_crawl_config import CommonCrawlConfig
from models.archive.enums import ArchiveKind, ArchiveMatch, ArchiveName
from models.archive.history.key_reset import KeyReset
from models.archive.history.price_history import PriceHistory
from models.archive.survey.archive_survey import ArchiveSurvey
from models.archive.survey.archive_survey_row import ArchiveSurveyRow
from models.cloud.enums import CloudProvider


def test_a_target_with_a_scheme_is_rejected() -> None:
    with pytest.raises(ValidationError, match="without scheme"):
        ArchiveTarget(url="https://aws.amazon.com/ec2/pricing/")


def test_a_url_filter_must_be_plain_text() -> None:
    with pytest.raises(ValidationError, match="lower-case letters"):
        ArchiveTarget(url="www.example.com/", match=ArchiveMatch.PREFIX, contains="pric.*")


def test_a_target_listed_twice_is_rejected_but_not_with_another_filter() -> None:
    target = {"url": "www.example.com/", "match": "prefix", "contains": "pric"}

    with pytest.raises(ValidationError, match="listed twice"):
        ArchiveConfig.model_validate({"providers": {"civo": [target, target]}})
    config = ArchiveConfig.model_validate({"providers": {"civo": [target, {**target, "contains": "prezz"}]}})
    assert config.targets() == 2


def test_a_prefix_target_excludes_the_pages_its_patterns_find() -> None:
    target = ArchiveTarget(url="intl.cloud.tencent.com/pricing/", match="prefix", exclude=[r"/pricing/es(\?|$)"])

    assert target.excluded("intl.cloud.tencent.com/pricing/es")
    assert target.excluded("intl.cloud.tencent.com/pricing/es?tab=1")
    assert not target.excluded("intl.cloud.tencent.com/pricing/escalation")
    assert not ArchiveTarget(url="www.civo.com/", match="prefix").excluded("civo.com/pricing")


@pytest.mark.parametrize(
    ("target", "error"),
    [
        ({"url": "www.civo.com/pricing", "exclude": ["/es$"]}, "`prefix` target"),
        ({"url": "www.civo.com/", "match": "prefix", "exclude": ["/(es$"]}, "regular expression"),
        ({"url": "www.civo.com/", "match": "prefix", "exclude": ["/Pricing"]}, "lower-case"),
    ],
)
def test_the_excluded_pages_are_lower_case_patterns_of_a_prefix_target(
    target: Dict[str, JsonValue], error: str
) -> None:
    with pytest.raises(ValidationError, match=error):
        ArchiveTarget.model_validate(target)


def test_the_asset_extensions_are_lower_case_names_without_dot_listed_once() -> None:
    assert ArchiveConfig(asset_extensions=["js", "woff2"]).asset_extensions == ["js", "woff2"]
    with pytest.raises(ValidationError, match="without dot"):
        ArchiveConfig(asset_extensions=[".js"])
    with pytest.raises(ValidationError, match="without dot"):
        ArchiveConfig(asset_extensions=["PNG"])
    with pytest.raises(ValidationError, match="listed twice"):
        ArchiveConfig(asset_extensions=["css", "css"])


def shipped() -> ArchiveConfig:
    return ArchiveConfig.model_validate(yaml.safe_load(PRICE_ARCHIVE_PATH.read_text(encoding="utf-8")))


def test_the_tencent_pages_drawn_by_scripts_since_2020_are_read_until_2019_only() -> None:
    targets = {target.key(): target for target in shipped().providers[CloudProvider.TENCENT]}

    assert {key: target.until for key, target in targets.items() if target.until} == {
        "exact:cloud.tencent.com/document/product/213/6091": date(2019, 12, 31),
        "prefix:intl.cloud.tencent.com/pricing/": date(2019, 12, 31),
        "prefix:buy.cloud.tencent.com/price/": date(2019, 12, 31),
    }


def test_the_tencent_elasticsearch_page_showing_the_tcaplusdb_prices_is_never_read() -> None:
    (target,) = [
        target
        for target in shipped().providers[CloudProvider.TENCENT]
        if target.url == "intl.cloud.tencent.com/pricing/"
    ]

    assert target.excluded("intl.cloud.tencent.com/pricing/es")
    assert not target.excluded("intl.cloud.tencent.com/pricing/tcaplus")
    assert not target.excluded("intl.cloud.tencent.com/pricing/cvm")


def test_no_whole_site_listing_is_left_where_narrower_prefixes_hold_every_price() -> None:
    config = shipped()
    survey = ArchiveSurvey.model_validate(yaml.safe_load(PRICE_ARCHIVE_SURVEY_PATH.read_text(encoding="utf-8")))
    providers = (CloudProvider.CTYUN, CloudProvider.VOLCENGINE)
    surveyed = {
        (row.provider, row.url, row.match, row.contains, row.kind)
        for provider in providers
        for row in survey.of(provider)
    }
    keys = {provider: [target.key() for target in config.providers[provider]] for provider in providers}

    assert "prefix:www.ctyun.cn/~price" not in keys[CloudProvider.CTYUN]
    assert "prefix:www.volcengine.com/~pric" not in keys[CloudProvider.VOLCENGINE]
    assert "prefix:www.ctyun.cn/product/~price" in keys[CloudProvider.CTYUN]
    assert {"prefix:www.volcengine.com/pricing~pric", "prefix:www.volcengine.com/docs/508/65935~pric"} <= set(
        keys[CloudProvider.VOLCENGINE]
    )
    for provider in providers:
        for target in config.providers[provider]:
            assert (provider, target.url, target.match, target.contains, target.kind) in surveyed, target.key()


def test_the_key_names_the_match_and_the_filter() -> None:
    assert ArchiveTarget(url="www.example.com/pricing").key() == "exact:www.example.com/pricing"
    target = ArchiveTarget(url="www.example.com/", match=ArchiveMatch.PREFIX, contains="pric")
    assert target.key() == "prefix:www.example.com/~pric"


def row(provider: CloudProvider, first: Optional[date]) -> ArchiveSurveyRow:
    return ArchiveSurveyRow(
        provider=provider, url="www.example.com/", match=ArchiveMatch.EXACT, kind=ArchiveKind.PAGE, first=first
    )


def test_the_survey_finds_each_provider_s_earliest_capture() -> None:
    survey = ArchiveSurvey(
        rows=[
            row(CloudProvider.CIVO, date(2020, 1, 1)),
            row(CloudProvider.AWS, date(2012, 5, 1)),
            row(CloudProvider.AWS, date(2010, 2, 1)),
            row(CloudProvider.SCALEWAY, None),
        ]
    )

    assert survey.providers() == [CloudProvider.AWS, CloudProvider.SCALEWAY, CloudProvider.CIVO]
    assert survey.earliest(CloudProvider.AWS) == date(2010, 2, 1)
    assert survey.earliest(CloudProvider.SCALEWAY) is None
    assert len(survey.of(CloudProvider.AWS)) == 2


def test_a_key_reset_covers_its_provider_and_span_only() -> None:
    every = KeyReset.model_validate({"since": "2026-10-31", "until": "2026-11-30", "reason": "stable keys"})
    one = KeyReset.model_validate({"provider": "tencent-cloud", "since": "2026-10-29", "reason": "status"})
    history = PriceHistory(key_resets=[every, one])

    assert history.reset(CloudProvider.AWS, date(2026, 11, 2))
    assert not history.reset(CloudProvider.AWS, date(2026, 12, 1))
    assert history.reset(CloudProvider.TENCENT, date(2026, 10, 29))
    assert not history.reset(CloudProvider.TENCENT, date(2026, 10, 30))


def test_a_key_reset_cannot_end_before_it_starts() -> None:
    with pytest.raises(ValidationError, match="on or after"):
        KeyReset.model_validate({"since": "2026-10-31", "until": "2026-10-01", "reason": "stable keys"})


def test_a_source_target_is_keyed_apart_from_the_page_of_the_same_url() -> None:
    page = {"url": "www.civo.com/pricing"}
    source = {"url": "www.civo.com/pricing", "kind": "source", "whole": True}

    config = ArchiveConfig.model_validate({"providers": {"civo": [page, source]}})

    assert [target.key() for target in config.providers[CloudProvider.CIVO]] == [
        "exact:www.civo.com/pricing",
        "exact:www.civo.com/pricing#source",
    ]
    with pytest.raises(ValidationError, match="listed twice"):
        ArchiveConfig.model_validate({"providers": {"civo": [source, source]}})


def test_only_a_source_target_lists_every_price_of_its_services() -> None:
    with pytest.raises(ValidationError, match="`source` target"):
        ArchiveTarget(url="www.civo.com/pricing", kind=ArchiveKind.PAGE, whole=True)


def test_the_free_query_parameters_are_lower_case_names_listed_once() -> None:
    with pytest.raises(ValidationError, match="lower-case"):
        ArchiveConfig(source_free_parameters=["pageToken"])
    with pytest.raises(ValidationError, match="listed twice"):
        ArchiveConfig(source_free_parameters=["page", "page"])


def test_common_crawl_picks_the_first_crawls_of_each_year() -> None:
    config = CommonCrawlConfig()
    crawls = ["CC-MAIN-2019-09", "CC-MAIN-2019-04", "CC-MAIN-2020-05", "CC-MAIN-2019-13", "CC-NEWS-2019-01"]

    assert config.pick(crawls, 1) == ["CC-MAIN-2019-04", "CC-MAIN-2020-05"]
    assert config.pick(crawls, 2) == ["CC-MAIN-2019-04", "CC-MAIN-2019-09", "CC-MAIN-2020-05"]
    assert config.pick(crawls, 0) == ["CC-MAIN-2019-04", "CC-MAIN-2019-09", "CC-MAIN-2019-13", "CC-MAIN-2020-05"]


def test_common_crawl_is_read_over_https_and_each_provider_once() -> None:
    with pytest.raises(ValidationError, match="https URL ending"):
        CommonCrawlConfig(data_url="https://data.commoncrawl.org")
    with pytest.raises(ValidationError, match="https URL"):
        CommonCrawlConfig(collinfo_url="http://index.commoncrawl.org/collinfo.json")
    with pytest.raises(ValidationError, match="listed twice"):
        CommonCrawlConfig.model_validate({"providers": ["gcore", "gcore"]})


def test_the_capture_years_are_sorted_plausible_years() -> None:
    base = {"provider": "civo", "url": "www.civo.com/", "match": "exact", "kind": "page"}

    assert ArchiveSurveyRow.model_validate({**base, "years": [2019, 2021]}).archive is ArchiveName.WAYBACK
    with pytest.raises(ValidationError, match="sorted years"):
        ArchiveSurveyRow.model_validate({**base, "years": [2021, 2019]})
    with pytest.raises(ValidationError, match="between 1990"):
        ArchiveSurveyRow.model_validate({**base, "years": [1980]})


def test_the_survey_rows_of_a_provider_are_those_of_one_archive() -> None:
    common = ArchiveSurveyRow(
        provider=CloudProvider.CIVO,
        url="www.civo.com/",
        match=ArchiveMatch.EXACT,
        kind=ArchiveKind.PAGE,
        first=date(2015, 1, 1),
        archive=ArchiveName.COMMON_CRAWL,
    )
    survey = ArchiveSurvey(rows=[row(CloudProvider.CIVO, date(2020, 1, 1)), common])

    assert survey.of(CloudProvider.CIVO) == [survey.rows[0]]
    assert survey.of(CloudProvider.CIVO, ArchiveName.COMMON_CRAWL) == [common]
    assert survey.earliest(CloudProvider.CIVO) == date(2020, 1, 1)
