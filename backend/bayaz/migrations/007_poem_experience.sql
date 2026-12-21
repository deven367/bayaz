ALTER TABLE person ADD COLUMN lifespan TEXT;
ALTER TABLE person ADD COLUMN place TEXT;
ALTER TABLE person ADD COLUMN tradition TEXT;
ALTER TABLE person ADD COLUMN capsule TEXT;

ALTER TABLE work ADD COLUMN story TEXT;
ALTER TABLE work ADD COLUMN source_url TEXT;

ALTER TABLE verse ADD COLUMN language TEXT NOT NULL DEFAULT 'ur';

ALTER TABLE occurrence ADD COLUMN bayaan TEXT;
ALTER TABLE occurrence ADD COLUMN bayaan_ms INTEGER CHECK (bayaan_ms IS NULL OR bayaan_ms >= 0);
ALTER TABLE occurrence ADD COLUMN movement TEXT;
ALTER TABLE occurrence ADD COLUMN sung_lines INTEGER CHECK (sung_lines IS NULL OR sung_lines > 0);
ALTER TABLE occurrence ADD COLUMN callback_work_id TEXT REFERENCES work(id);

CREATE INDEX IF NOT EXISTS occurrence_by_recording_seq ON occurrence(recording_id, seq);

-- Verses captured only in Devanagari were stored before a language column existed.
UPDATE verse SET language = 'hi'
WHERE EXISTS (SELECT 1 FROM reading JOIN reading_line ON reading_line.reading_id = reading.id
              WHERE reading.verse_id = verse.id AND script = 'hi')
  AND NOT EXISTS (SELECT 1 FROM reading JOIN reading_line ON reading_line.reading_id = reading.id
                  WHERE reading.verse_id = verse.id AND script = 'ur');
