CREATE TABLE channel (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    channel_id TEXT,
    tradition TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE channel_video (
    video_id TEXT PRIMARY KEY,
    channel_db_id TEXT NOT NULL REFERENCES channel(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    duration_s INTEGER,
    published_at TEXT,
    fetched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX channel_video_by_channel ON channel_video(channel_db_id);

DROP TABLE search_token;

CREATE VIRTUAL TABLE search_token USING fts5(
    literal, normalized, phonetic, script, joined, cross_script,
    tokenize = "unicode61 remove_diacritics 0 categories 'L* N* Co M*'"
);
