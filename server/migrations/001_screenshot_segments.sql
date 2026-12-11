CREATE TABLE IF NOT EXISTS screenshot_segments (
    uuid TEXT PRIMARY KEY,
    device_id TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ NOT NULL,
    width INTEGER NOT NULL CHECK (width > 0),
    height INTEGER NOT NULL CHECK (height > 0),
    fps INTEGER NOT NULL CHECK (fps > 0),
    frame_count INTEGER NOT NULL CHECK (frame_count BETWEEN 1 AND 60),
    offsets_ms INTEGER[] NOT NULL,
    size_bytes BIGINT NOT NULL CHECK (size_bytes > 0),
    path TEXT NOT NULL,
    received_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT screenshot_segments_device_id_fkey
        FOREIGN KEY (device_id) REFERENCES devices(device_id) ON DELETE CASCADE,
    CONSTRAINT screenshot_segments_check CHECK (ended_at >= started_at),
    CONSTRAINT screenshot_segments_height_check CHECK (height <= 720),
    CONSTRAINT screenshot_segments_width_check CHECK (width <= 1280)
);

CREATE INDEX IF NOT EXISTS idx_segments_device_time
    ON screenshot_segments (device_id, started_at DESC);

CREATE INDEX IF NOT EXISTS idx_segments_span
    ON screenshot_segments (device_id, started_at, ended_at);
