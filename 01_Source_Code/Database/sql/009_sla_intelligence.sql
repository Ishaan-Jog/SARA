-- 009: Predictive SLA Intelligence (AI-8).
-- Requires: 008_policy_catalog.sql (category_policy view), incidents.sql.
-- Safe to re-run.

-- docker/schema.sql empties search_path; name the schema explicitly.
SET search_path = public;

BEGIN;

-- 1. Illustrative capacity per department (demo configuration, not measured staff throughput).
CREATE TABLE IF NOT EXISTS sla_department_capacity (
    department_id INTEGER PRIMARY KEY REFERENCES departments(id) ON DELETE CASCADE,
    max_active_work_units INTEGER NOT NULL CHECK (max_active_work_units > 0)
);

INSERT INTO sla_department_capacity (department_id, max_active_work_units)
SELECT id, 10 FROM departments
ON CONFLICT (department_id) DO NOTHING;


-- 2. Historical outcomes: human-resolved, non-restricted, completed sample cases only.
--    breached uses each record's own sla_days (never the live SLA).
CREATE OR REPLACE VIEW sla_history_outcomes AS
SELECT
    h.grievance_id,
    h.category_id,
    h.department_id,
    h.submission_date,
    h.resolution_date,
    (h.resolution_date - h.submission_date) AS resolution_days,
    h.sla_days,
    (h.resolution_date - h.submission_date) > h.sla_days AS breached
FROM demo_grievances h
JOIN demo_categories c ON c.category_id = h.category_id
WHERE h.status IN ('Resolved', 'Closed')
  AND h.resolution_date IS NOT NULL
  AND h.resolution_actor = 'HUMAN_OFFICER'
  AND h.ai_auto_closed = FALSE
  AND h.sensitive = FALSE AND h.identity_hiding = FALSE
  AND c.sensitive = FALSE AND c.identity_hiding = FALSE;


-- 3. Live workload. A confirmed incident counts once per department;
--    each ungrouped active complaint counts once. Raw report count kept separately.
CREATE OR REPLACE VIEW sla_department_workload AS
SELECT
    d.id AS department_id,
    COUNT(c.id) AS active_reports,
    COUNT(DISTINCT m.incident_id)
      + COUNT(c.id) FILTER (WHERE m.incident_id IS NULL) AS active_work_units
FROM departments d
LEFT JOIN complaints c
    ON c.department_id = d.id
   AND c.status IN ('Pending', 'Assigned', 'In Progress', 'Reopened')
LEFT JOIN incident_members m ON m.complaint_id = c.id
GROUP BY d.id;


-- 4. Live complaints that may be risk-scored: active, with a deadline,
--    mapped to the official catalog, and not restricted.
CREATE OR REPLACE VIEW sla_risk_eligible AS
SELECT
    c.id AS complaint_id,
    c.department_id,
    c.category_id,
    c.status,
    c.urgency,
    c.created_at,
    c.sla_deadline,
    p.external_category_id,
    p.external_department_id
FROM complaints c
JOIN category_policy p ON p.category_id = c.category_id
WHERE c.status IN ('Pending', 'Assigned', 'In Progress', 'Reopened')
  AND c.sla_deadline IS NOT NULL
  AND c.sla_deadline > c.created_at
  AND p.mapped = TRUE
  AND p.sensitive = FALSE
  AND p.identity_hiding = FALSE;


-- 5. Advisory alerts: latest snapshot per complaint and deadline.
CREATE TABLE IF NOT EXISTS sla_risk_alerts (
    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
    sla_deadline TIMESTAMPTZ NOT NULL,
    risk_score DOUBLE PRECISION NOT NULL CHECK (risk_score BETWEEN 0 AND 1),
    risk_level TEXT NOT NULL CHECK (risk_level IN ('normal', 'watch', 'high')),
    alert_details JSONB NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_evaluated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (complaint_id, sla_deadline)
);

CREATE INDEX IF NOT EXISTS sla_risk_alerts_active_idx
    ON sla_risk_alerts(active, risk_score DESC);

-- Docker / shared databases log in as limited roles that only received grants
-- on tables existing at init time. Grant the new objects to whichever exist.
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY CASE WHEN current_database() LIKE '%test%'
                            THEN ARRAY['sara_tester']
                            ELSE ARRAY['sara_app', 'sara_developer'] END
    LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('GRANT SELECT ON public.sla_history_outcomes, public.sla_department_workload, public.sla_risk_eligible TO %I', r);
            EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON public.sla_department_capacity, public.sla_risk_alerts TO %I', r);
        END IF;
    END LOOP;
END $$;

COMMIT;
