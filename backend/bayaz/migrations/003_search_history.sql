CREATE TABLE interaction_event (
    id TEXT PRIMARY KEY,
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('dil', 'visit', 'listen', 'annotate')),
    occurred_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE daily_selection (
    date TEXT NOT NULL,
    ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
    verse_id TEXT NOT NULL REFERENCES verse(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    pool TEXT NOT NULL,
    dismissed_at TEXT,
    PRIMARY KEY (date, ordinal)
);

CREATE INDEX interaction_by_verse ON interaction_event(verse_id, kind, occurred_at);
CREATE INDEX selection_by_verse ON daily_selection(verse_id, date);

CREATE VIRTUAL TABLE search_token USING fts5(
    literal, normalized, phonetic, script, joined, cross_script,
    tokenize = 'unicode61 remove_diacritics 0'
);

CREATE VIRTUAL TABLE search_trigram USING fts5(
    normalized, phonetic, script, joined,
    tokenize = 'trigram'
);

CREATE VIEW authorship AS
SELECT claim.*, person.name AS person_name,
    row_number() OVER (
        PARTITION BY verse_id
        ORDER BY CASE status
            WHEN 'accepted' THEN 1 WHEN 'supported' THEN 2
            WHEN 'traditional' THEN 3 WHEN 'suggested' THEN 4 WHEN 'disputed' THEN 5
        END, claim.id
    ) AS priority
FROM claim JOIN person ON person.id = claim.person_id
WHERE relation = 'authorship' AND status != 'rejected';

CREATE VIEW verse_activity AS
SELECT verse_id,
    count(*) FILTER (WHERE kind = 'dil') AS dil_count,
    max(occurred_at) FILTER (WHERE kind IN ('visit', 'listen', 'annotate')) AS last_visited_at
FROM interaction_event
GROUP BY verse_id;
