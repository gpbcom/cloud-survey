-- name: market-shares(segment, area, device, metric, source)
-- The market shares of a segment in an area, measured on a device, from one publisher, by period then label.
SELECT period, label, granularity, value, estimate
FROM market_shares
WHERE segment = :segment AND area = :area AND device = :device AND metric = :metric AND source = :source
ORDER BY period, label;
