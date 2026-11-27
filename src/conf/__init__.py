from __future__ import annotations

# Standard Library Imports.
from pathlib import Path
from typing import Final

CONF_DIR: Final[Path] = Path(__file__).parent
LOGGER_CONFIG_PATH: Final[Path] = CONF_DIR / "logger.yaml"
CLASSIFICATION_RULES_PATH: Final[Path] = CONF_DIR / "classification.yaml"
TAXONOMY_DIR: Final[Path] = CONF_DIR / "taxonomy"
TAXONOMY_SEED_PATH: Final[Path] = TAXONOMY_DIR / "taxonomy.yaml"
LABEL_SEED_PATH: Final[Path] = TAXONOMY_DIR / "label-seed.yaml"
TAXONOMY_PROMPTS_PATH: Final[Path] = TAXONOMY_DIR / "prompts.yaml"
LLM_CONFIG_PATH: Final[Path] = CONF_DIR / "llm.yaml"
# The secrets of the project (the API keys), never committed: read into the environment at start (`EnvFileLoader`).
ENV_FILE_PATH: Final[Path] = CONF_DIR.parents[1] / ".env"
SETTINGS_PATH: Final[Path] = CONF_DIR / "settings.yaml"
HELP_PATH: Final[Path] = CONF_DIR / "help.yaml"
CURATED_DIR: Final[Path] = CONF_DIR.parents[1] / "data" / "curated"
METRICS_DIR: Final[Path] = CONF_DIR / "metrics"
METRICS_CATALOG_PATH: Final[Path] = METRICS_DIR / "metrics.yaml"
STATS_CHARTS_PATH: Final[Path] = CONF_DIR / "stats" / "synergy-charts.yaml"
STATS_DIR: Final[Path] = CONF_DIR / "stats"
HOME_MARKETS_DIR: Final[Path] = STATS_DIR / "home-markets"
MANUAL_METRICS_PATH: Final[Path] = METRICS_DIR / "manual-metrics.yaml"
METRIC_COLLECTORS_PATH: Final[Path] = METRICS_DIR / "collectors.yaml"
CHRONOLOGY_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "leaders-chronology.md"
MARKETS_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "market-shares-and-stocks.md"
COMPANIES_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "company-financials-and-rd.md"
ANALYSIS_DIR: Final[Path] = CONF_DIR / "analysis"
COMPOUNDING_PATH: Final[Path] = ANALYSIS_DIR / "compounding.yaml"
NICHES_PATH: Final[Path] = ANALYSIS_DIR / "niches.yaml"
ECOSYSTEMS_PATH: Final[Path] = ANALYSIS_DIR / "ecosystems.yaml"
PRICING_PATH: Final[Path] = ANALYSIS_DIR / "pricing.yaml"
PRICE_COVERAGE_DIR: Final[Path] = CONF_DIR / "prices" / "coverage"
PRICE_PROFILES_PATH: Final[Path] = CONF_DIR / "prices" / "usage-profiles.yaml"
PRICE_ARCHIVE_PATH: Final[Path] = CONF_DIR / "prices" / "archive.yaml"
PRICE_ARCHIVE_SURVEY_PATH: Final[Path] = CONF_DIR / "prices" / "archive-survey.yaml"
PRICE_HISTORY_PATH: Final[Path] = CONF_DIR / "prices" / "history.yaml"
PRICE_COMPARISON_PATH: Final[Path] = CONF_DIR / "prices" / "comparison.yaml"
PRICE_BENCHMARK_PATH: Final[Path] = CONF_DIR / "prices" / "benchmark.yaml"
PRICE_REGIONS_PATH: Final[Path] = CONF_DIR / "prices" / "regions.yaml"
USAGE_ASSUMPTIONS_PATH: Final[Path] = CONF_DIR / "prices" / "usage-assumptions.yaml"
GROWTH_SCENARIOS_PATH: Final[Path] = CONF_DIR / "prices" / "growth-scenarios.yaml"
COMPOUNDING_DOC_PATH: Final[Path] = (
    CONF_DIR.parents[1] / "docs" / "analysis" / "service-capability-compounding-results.md"
)
NICHES_DOC_PATH: Final[Path] = (
    CONF_DIR.parents[1] / "docs" / "analysis" / "market-models" / "10-niche-dynamics-cooperation.md"
)
ECOSYSTEMS_DOC_PATH: Final[Path] = NICHES_DOC_PATH
PRICE_HISTORY_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "technical" / "22-price-sources.md"
PRICING_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "price-history.md"
CREDIBILITY_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "simulator-credibility.md"
PRICE_BENCHMARK_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "price-benchmark.md"
CONTRIBUTION_DOC_PATH: Final[Path] = CONF_DIR.parents[1] / "docs" / "analysis" / "project-contribution.md"
