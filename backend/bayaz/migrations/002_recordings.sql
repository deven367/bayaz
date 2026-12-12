CREATE TABLE performance (
    id TEXT PRIMARY KEY,
    performer_id TEXT NOT NULL REFERENCES person(id),
    title TEXT NOT NULL,
    date TEXT,
    venue TEXT,
    notes TEXT
);

CREATE TABLE recording (
    id TEXT PRIMARY KEY,
    performance_id TEXT NOT NULL REFERENCES performance(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL,
    external_id TEXT,
    duration_ms INTEGER CHECK (duration_ms >= 0),
    fingerprint TEXT
);

CREATE TABLE occurrence (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recording(id) ON DELETE CASCADE,
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    reading_id TEXT,
    start_ms INTEGER CHECK (start_ms >= 0),
    end_ms INTEGER CHECK (end_ms >= start_ms),
    role TEXT NOT NULL DEFAULT 'base' CHECK (role IN ('base', 'girah', 'repetition', 'improv')),
    seq INTEGER NOT NULL CHECK (seq > 0),
    parent_occurrence_id TEXT,
    note TEXT,
    UNIQUE (recording_id, seq),
    UNIQUE (recording_id, id),
    FOREIGN KEY (verse_id, reading_id) REFERENCES reading(verse_id, id),
    FOREIGN KEY (recording_id, parent_occurrence_id) REFERENCES occurrence(recording_id, id)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE bookmark (
    id TEXT PRIMARY KEY,
    occurrence_id TEXT NOT NULL REFERENCES occurrence(id) ON DELETE CASCADE,
    anchor_ms INTEGER NOT NULL CHECK (anchor_ms >= 0),
    clip_start_ms INTEGER CHECK (clip_start_ms >= 0 AND clip_start_ms <= anchor_ms),
    clip_end_ms INTEGER CHECK (clip_end_ms >= anchor_ms),
    note TEXT,
    dil INTEGER NOT NULL DEFAULT 0 CHECK (dil >= 0)
);

CREATE INDEX occurrence_by_verse ON occurrence(verse_id);
