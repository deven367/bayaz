CREATE TABLE person (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    variants TEXT NOT NULL DEFAULT '[]',
    takhallus TEXT
);

CREATE TABLE source (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    UNIQUE (title, url)
);

CREATE TABLE work (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL COLLATE NOCASE,
    form TEXT NOT NULL DEFAULT 'ghazal',
    language TEXT NOT NULL DEFAULT 'ur',
    radif TEXT,
    qafiya_family TEXT,
    behr TEXT
);

CREATE TABLE verse (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('sher', 'misra', 'stanza', 'fragment')),
    preferred_reading_id TEXT,
    completeness TEXT NOT NULL DEFAULT 'complete',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    FOREIGN KEY (id, preferred_reading_id) REFERENCES reading(verse_id, id)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE work_verse (
    work_id TEXT NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position > 0),
    role TEXT NOT NULL DEFAULT 'body',
    source_id TEXT REFERENCES source(id),
    PRIMARY KEY (work_id, verse_id),
    UNIQUE (work_id, position)
);

CREATE TABLE reading (
    id TEXT PRIMARY KEY,
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('published', 'performed', 'remembered', 'editorial')),
    source_id TEXT REFERENCES source(id),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    UNIQUE (verse_id, id)
);

CREATE TABLE reading_line (
    reading_id TEXT NOT NULL REFERENCES reading(id) ON DELETE CASCADE,
    line_no INTEGER NOT NULL CHECK (line_no > 0),
    script TEXT NOT NULL CHECK (script IN ('ur', 'roman', 'hi', 'fa')),
    text TEXT NOT NULL CHECK (length(trim(text)) > 0),
    PRIMARY KEY (reading_id, line_no, script)
);

CREATE TABLE claim (
    id TEXT PRIMARY KEY,
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    person_id TEXT NOT NULL REFERENCES person(id),
    relation TEXT NOT NULL DEFAULT 'authorship',
    status TEXT NOT NULL CHECK (status IN (
        'suggested', 'supported', 'accepted', 'disputed', 'rejected', 'traditional'
    )),
    rationale TEXT
);

CREATE TABLE claim_evidence (
    id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL REFERENCES claim(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES source(id),
    stance TEXT NOT NULL CHECK (stance IN ('supporting', 'contradicting')),
    locator TEXT,
    UNIQUE (claim_id, source_id, stance, locator)
);

CREATE TABLE interpretation (
    id TEXT PRIMARY KEY,
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('literal', 'majazi', 'haqiqi', 'personal', 'commentary')),
    body TEXT NOT NULL CHECK (length(trim(body)) > 0),
    author TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE lexeme (
    id TEXT PRIMARY KEY,
    headword_roman TEXT NOT NULL,
    headword_ur TEXT NOT NULL,
    origin TEXT,
    gloss TEXT NOT NULL,
    resonance TEXT,
    UNIQUE (headword_roman, headword_ur, gloss)
);

CREATE TABLE lexeme_alias (
    lexeme_id TEXT NOT NULL REFERENCES lexeme(id) ON DELETE CASCADE,
    script TEXT NOT NULL CHECK (script IN ('roman', 'ur')),
    text TEXT NOT NULL,
    PRIMARY KEY (lexeme_id, script, text)
);

CREATE TABLE sense (
    id TEXT PRIMARY KEY,
    lexeme_id TEXT NOT NULL REFERENCES lexeme(id) ON DELETE CASCADE,
    gloss TEXT NOT NULL,
    notes TEXT,
    UNIQUE (lexeme_id, id)
);

CREATE TABLE verse_lexeme (
    verse_id TEXT NOT NULL,
    reading_id TEXT NOT NULL,
    line_no INTEGER NOT NULL,
    script TEXT NOT NULL,
    lexeme_id TEXT NOT NULL REFERENCES lexeme(id),
    sense_id TEXT,
    start_char INTEGER NOT NULL CHECK (start_char >= 0),
    end_char INTEGER NOT NULL CHECK (end_char > start_char),
    PRIMARY KEY (reading_id, line_no, script, start_char, lexeme_id),
    FOREIGN KEY (verse_id, reading_id) REFERENCES reading(verse_id, id) ON DELETE CASCADE,
    FOREIGN KEY (reading_id, line_no, script)
        REFERENCES reading_line(reading_id, line_no, script) ON DELETE CASCADE,
    FOREIGN KEY (lexeme_id, sense_id) REFERENCES sense(lexeme_id, id)
);

CREATE TABLE motif (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL
);

CREATE TABLE verse_motif (
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    motif_id TEXT NOT NULL REFERENCES motif(id) ON DELETE CASCADE,
    PRIMARY KEY (verse_id, motif_id)
);

CREATE INDEX work_verse_by_verse ON work_verse(verse_id);
CREATE INDEX claim_by_verse ON claim(verse_id);
CREATE INDEX claim_by_person ON claim(person_id, verse_id);
CREATE INDEX interpretation_by_verse ON interpretation(verse_id);
CREATE INDEX verse_lexeme_by_lexeme ON verse_lexeme(lexeme_id, verse_id);
CREATE INDEX verse_lexeme_by_verse ON verse_lexeme(verse_id);
CREATE INDEX verse_motif_by_motif ON verse_motif(motif_id, verse_id);
