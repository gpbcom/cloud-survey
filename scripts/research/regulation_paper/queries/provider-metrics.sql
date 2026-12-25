-- name: provider-metrics(metric, providers)
-- A measure of the providers (every provider when `providers` is null), by provider then period.
SELECT provider, period, metric, value
FROM provider_metrics
WHERE metric = :metric AND (:providers::TEXT[] IS NULL OR provider = ANY(:providers::TEXT[]))
ORDER BY provider, period;
