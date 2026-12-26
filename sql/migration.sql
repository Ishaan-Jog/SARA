
BEGIN;

CREATE TABLE users (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    username VARCHAR(100) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,

    role VARCHAR(20) NOT NULL DEFAULT 'citizen'
        CHECK (role IN ('citizen', 'officer', 'admin')),

    department_id INTEGER REFERENCES departments(id),

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    CHECK (
        (role = 'officer' AND department_id IS NOT NULL)
        OR
        (role IN ('citizen', 'admin') AND department_id IS NULL)
    )
);

CREATE TABLE categories (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,

    department_id INTEGER NOT NULL
        REFERENCES departments(id),

    sla_hours INTEGER NOT NULL
        CHECK (sla_hours > 0)
);

ALTER TABLE complaints
ADD COLUMN citizen_id INTEGER REFERENCES users(id),
ADD COLUMN category_id INTEGER REFERENCES categories(id),
ADD COLUMN sla_deadline TIMESTAMPTZ,
ADD COLUMN resolved_at TIMESTAMPTZ,
ADD COLUMN escalated_at TIMESTAMPTZ,
ADD COLUMN resolution_note TEXT;

INSERT INTO categories (
    code, name, department_id, sla_hours
)
SELECT
    v.code,
    v.name,
    d.id,
    v.sla_hours
FROM (
    VALUES
        ('water_leakage', 'Water leakage', 'Water Supply', 48),
        ('low_water_pressure', 'Low water pressure', 'Water Supply', 72),
        ('streetlight', 'Broken streetlight', 'Electrical', 48),
        ('pothole', 'Potholes', 'Road Maintenance', 120),
        ('garbage', 'Garbage collection', 'Sanitation', 24),
        ('drainage', 'Blocked drainage', 'Sanitation', 36)
) AS v(code, name, department_name, sla_hours)
JOIN departments d
    ON d.name = v.department_name;

CREATE INDEX idx_complaints_citizen
ON complaints(citizen_id);

CREATE INDEX idx_complaints_category
ON complaints(category_id);

CREATE INDEX idx_complaints_sla
ON complaints(sla_deadline)
WHERE status <> 'Resolved';

COMMIT;
