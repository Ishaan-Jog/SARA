-- 014: the ACTIVE policy version decides sensitivity, identity hiding and auto-resolution.
--
-- Before this, the policy gate (category_policy) and the restricted check
-- (duplicate_category_policy, used by authorization.protected) read only the V1
-- master in demo_categories. After an update such as the official V4, which marks
-- C005 (water quality) sensitive, NEW complaints were still judged on V1 flags, and
-- categories added by an update (C031-C060) were treated as unmapped.
--
-- Now both views use the active version's row when there is one, else the V1 master.
-- With no version activated (V1) nothing changes. Safe to re-run.

SET search_path = public;

BEGIN;

CREATE OR REPLACE VIEW category_policy AS
WITH active AS (
    SELECT pc.*
    FROM policy_categories pc
    JOIN policy_versions pv ON pv.version = pc.version AND pv.is_active
)
SELECT
    c.id AS category_id,
    c.code,
    c.external_category_id,
    (p.category_id IS NOT NULL OR a.category_id IS NOT NULL) AS mapped,
    COALESCE(a.sensitive, p.sensitive, TRUE) AS sensitive,
    COALESCE(a.identity_hiding, p.identity_hiding, TRUE) AS identity_hiding,
    COALESCE(a.auto_resolution_allowed, p.auto_resolution_allowed, FALSE) AS auto_resolution_allowed,
    COALESCE(a.default_priority, p.default_priority) AS default_priority,
    COALESCE(a.policy_note, p.policy_note) AS policy_note,
    COALESCE(a.responsible_department_id, p.responsible_department_id) AS external_department_id
FROM categories c
LEFT JOIN demo_categories p ON p.category_id = c.external_category_id
LEFT JOIN active a ON a.category_id = c.external_category_id;

CREATE OR REPLACE VIEW duplicate_category_policy AS
WITH active AS (
    SELECT pc.*
    FROM policy_categories pc
    JOIN policy_versions pv ON pv.version = pc.version AND pv.is_active
)
SELECT
    c.id AS category_id,
    c.external_category_id AS demo_category_id,
    COALESCE(a.sensitive, p.sensitive) AS sensitive,
    COALESCE(a.identity_hiding, p.identity_hiding) AS identity_hiding
FROM categories c
LEFT JOIN demo_categories p ON p.category_id = c.external_category_id
LEFT JOIN active a ON a.category_id = c.external_category_id
WHERE p.category_id IS NOT NULL OR a.category_id IS NOT NULL;

COMMIT;
