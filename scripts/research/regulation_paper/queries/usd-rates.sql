-- name: usd-rates(currencies)
-- The latest exchange rate of each currency, in US dollars per unit.
SELECT DISTINCT ON (currency) currency, usd_per_unit
FROM fx_rates
WHERE currency = ANY(:currencies::TEXT[])
ORDER BY currency, day DESC;
