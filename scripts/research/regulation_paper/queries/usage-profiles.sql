-- name: usage-profiles()
-- The use cases not deleted, their items as JSON text, by name.
SELECT name, items::TEXT AS items
FROM usage_profiles
WHERE deleted_at IS NULL
ORDER BY name;
