CREATE TABLE IF NOT EXISTS employee_messages (
    message_id text PRIMARY KEY,
    org_id text NOT NULL,
    employee_id text NOT NULL,
    sender_admin_id text REFERENCES admins(admin_id) ON DELETE SET NULL,
    sender_name text NOT NULL,
    body text NOT NULL,
    created_at timestamptz NOT NULL,
    delivered_at timestamptz,
    delivery_device_id text REFERENCES devices(device_id) ON DELETE SET NULL,
    acknowledged_at timestamptz,
    acknowledged_device_id text REFERENCES devices(device_id) ON DELETE SET NULL,
    CONSTRAINT employee_messages_employee_fk
        FOREIGN KEY (org_id, employee_id)
        REFERENCES employees (org_id, employee_id)
        ON DELETE CASCADE,
    CONSTRAINT employee_messages_body_length_check
        CHECK (length(body) BETWEEN 1 AND 500)
);

CREATE INDEX IF NOT EXISTS idx_employee_messages_employee_created
    ON employee_messages (org_id, employee_id, created_at DESC);
