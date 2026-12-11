CREATE TABLE IF NOT EXISTS employee_activity_feedback (
    feedback_id text PRIMARY KEY,
    org_id text NOT NULL,
    employee_id text NOT NULL,
    interval_uuid text NOT NULL,
    app_name text NOT NULL,
    reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 40),
    note text NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    created_at timestamptz NOT NULL,
    CONSTRAINT employee_activity_feedback_employee_fk
        FOREIGN KEY (org_id, employee_id)
        REFERENCES employees (org_id, employee_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_employee_activity_feedback_org_created
    ON employee_activity_feedback (org_id, created_at DESC);
