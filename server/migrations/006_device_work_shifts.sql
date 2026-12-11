CREATE TABLE IF NOT EXISTS device_work_shifts (
    uuid text PRIMARY KEY,
    device_id text NOT NULL REFERENCES devices(device_id) ON DELETE CASCADE,
    clocked_in_at timestamptz NOT NULL,
    clocked_out_at timestamptz,
    CHECK (clocked_out_at >= clocked_in_at)
);

CREATE INDEX IF NOT EXISTS idx_device_work_shifts_latest
    ON device_work_shifts (device_id, clocked_in_at DESC, uuid DESC);
