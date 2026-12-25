-- name: item-cheapest-prices(specs, units, models, arm_pattern, aws, aws_arm_type, byol_pattern, archive_pattern, infrequent_pattern)
-- The cheapest current first-tier unit price, in US dollars, of each use-case item at each provider.
-- `specs` is a JSON array of items: id, name (concept or family), by_family, unit, model, term, vcpu, memory_gib,
-- os, archive. A price belongs to a concept through its product, a service category shared with a member, a
-- members' price family (at a provider without member) or a price link. `units` and `models` narrow the rows read
-- to the current prices the items can use, which the partial index on (unit, model, provider) serves.
WITH specs AS (
    SELECT * FROM jsonb_to_recordset(:specs::JSONB) AS s(
        id INT, name TEXT, by_family BOOLEAN, unit TEXT, model TEXT, term TEXT, vcpu NUMERIC, memory_gib NUMERIC,
        os TEXT, archive BOOLEAN)),
members AS (
    SELECT sc.name AS concept, p.id, p.provider, p.service_categories
    FROM service_concepts sc
    JOIN concept_members cm ON cm.concept_id = sc.id AND NOT cm.excluded
    JOIN products p ON p.id = cm.product_id AND p.deleted_at IS NULL
    WHERE sc.name IN (SELECT name FROM specs WHERE NOT by_family)),
categories AS (SELECT DISTINCT concept, unnest(service_categories) AS slug FROM members),
covered AS (SELECT DISTINCT concept, provider FROM members),
usable AS MATERIALIZED (
    SELECT sp.id, sp.product_id, sp.provider, sp.service, sp.source_url, sp.family,
        COALESCE(sp.attributes ->> 'productName', '') AS product_name
    FROM service_prices sp
    WHERE sp.valid_to IS NULL AND sp.unit = ANY(:units::TEXT[]) AND sp.model = ANY(:models::TEXT[])
        AND sp.price > 0 AND sp.unit_factor > 0 AND sp.tier_start = 0
        AND sp.attributes ->> 'component' IS NULL),
families AS (
    SELECT DISTINCT m.concept, lower(u.family) AS family
    FROM members m JOIN usable u ON u.product_id = m.id
    WHERE u.family IS NOT NULL
    UNION SELECT DISTINCT name, lower(name) FROM specs WHERE by_family),
matched AS (
    SELECT m.concept, u.id FROM members m JOIN usable u ON u.product_id = m.id
    UNION SELECT c.concept, u.id FROM categories c
        JOIN products pr ON c.slug = ANY(pr.service_categories) AND pr.deleted_at IS NULL
        JOIN usable u ON u.product_id = pr.id
    UNION SELECT f.concept, u.id FROM families f JOIN usable u ON lower(u.family) = f.family
        WHERE NOT EXISTS (SELECT 1 FROM covered cv WHERE cv.concept = f.concept AND cv.provider = u.provider)
    UNION SELECT m.concept, u.id FROM members m
        JOIN price_links pl ON pl.product_id = m.id
        JOIN usable u ON u.product_id IS NULL AND u.provider = pl.provider AND u.service = pl.service
            AND u.source_url = pl.source_url AND u.product_name = pl.detail),
rates AS (SELECT DISTINCT ON (currency) currency, usd_per_unit FROM fx_rates ORDER BY currency, day DESC),
offers AS (
    SELECT m.concept, sp.provider, sp.unit, sp.model, sp.term, sp.vcpu, sp.memory_gib, sp.os,
        sp.unit = 'gib-month' AND concat_ws(' ', sp.service, sp.family, sp.attributes::TEXT) ~* :archive_pattern
            AS archive,
        sp.unit = 'gib-month' AND concat_ws(' ', sp.service, sp.family, sp.attributes::TEXT) ~* :infrequent_pattern
            AS infrequent,
        min(sp.price / sp.unit_factor * CASE WHEN sp.currency = 'USD' THEN 1 ELSE r.usd_per_unit END) AS usd
    FROM matched m
    JOIN service_prices sp ON sp.id = m.id
    LEFT JOIN rates r ON r.currency = sp.currency
    WHERE COALESCE(sp.attributes ->> 'Tenancy', '') <> 'Host'
        AND sp.attributes::TEXT !~* :arm_pattern AND sp.attributes::TEXT !~* :byol_pattern
        AND NOT (sp.provider = :aws AND COALESCE(sp.instance_type, '') ~ :aws_arm_type)
        AND (sp.currency = 'USD' OR r.usd_per_unit IS NOT NULL)
    GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10)
SELECT s.id, o.provider, min(o.usd) AS usd
FROM specs s
JOIN offers o ON o.concept = s.name AND o.unit = s.unit AND o.model = s.model AND o.term = s.term
WHERE (s.vcpu IS NULL OR o.vcpu >= s.vcpu) AND (s.memory_gib IS NULL OR o.memory_gib >= s.memory_gib)
    AND (s.os IS NULL OR o.os IS NULL OR o.os ILIKE s.os)
    AND o.archive = s.archive AND (s.archive OR NOT o.infrequent)
GROUP BY 1, 2;
