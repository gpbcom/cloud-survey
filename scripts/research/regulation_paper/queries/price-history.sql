-- name: price-history(provider, regions, families, services)
-- Every version of a provider's priced rows, narrowed to regions, families and services when they are not null.
SELECT sp.provider, sp.sku_key, sp.service, COALESCE(sp.family, '') AS family, sp.region, sp.vcpu, sp.memory_gib,
    sp.os, sp.attributes::TEXT AS attributes, sp.unit, sp.unit_factor, sp.price, sp.currency, sp.model, sp.term,
    sp.tier_start, sp.effective_from, sp.valid_from, sp.valid_to
FROM service_prices sp
WHERE sp.provider = :provider AND sp.price IS NOT NULL
    AND (:regions::TEXT[] IS NULL OR sp.region = ANY(:regions::TEXT[]))
    AND (:families::TEXT[] IS NULL OR sp.family = ANY(:families::TEXT[]))
    AND (:services::TEXT[] IS NULL OR sp.service = ANY(:services::TEXT[]));
