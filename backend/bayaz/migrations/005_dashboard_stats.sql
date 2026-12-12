ALTER TABLE channel ADD COLUMN total_video_count INTEGER;
ALTER TABLE channel ADD COLUMN last_synced_at TEXT;
ALTER TABLE channel_video ADD COLUMN inspected_at TEXT;
ALTER TABLE channel_video ADD COLUMN subtitle_languages TEXT;
ALTER TABLE channel_video ADD COLUMN segment_count INTEGER;

CREATE TABLE video_inspection (
    video_id TEXT PRIMARY KEY,
    channel_id TEXT,
    channel_url TEXT,
    title TEXT,
    subtitle_languages TEXT NOT NULL DEFAULT '',
    segment_count INTEGER NOT NULL DEFAULT 0,
    inspected_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
