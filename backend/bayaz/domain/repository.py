from sqlite3 import Connection, Row
from typing import TypedDict
from uuid import uuid4


class NotFound(LookupError):
    pass


class VerseSummary(TypedDict):
    id: str
    kind: str
    roman_lines: list[str]
    urdu_lines: list[str]
    hindi_lines: list[str]
    poet_name: str | None
    attribution_status: str | None
    work_title: str | None
    role: str | None
    radif: str | None
    motifs: list[dict]
    dil_count: int
    has_variants: bool
    recording_count: int


class VerseDetail(TypedDict):
    id: str
    kind: str
    preferred_reading_id: str
    work: dict | None
    position: int | None
    role: str | None
    dil_count: int
    last_visited_at: str | None
    readings: list[dict]
    claims: list[dict]
    interpretations: list[dict]
    motifs: list[dict]
    lexemes: list[dict]
    recordings: list[dict]
    work_siblings: list[dict]


def new_id() -> str:
    return str(uuid4())


def rows(conn: Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params)]


CHANNEL_SUMMARY = """
    SELECT id, name, url, channel_id, tradition, notes,
           (SELECT count(*) FROM channel_video WHERE channel_db_id = channel.id) AS cached_video_count
    FROM channel
"""


def list_channels(conn: Connection) -> list[dict]:
    return rows(conn, CHANNEL_SUMMARY + " ORDER BY name COLLATE NOCASE, id")


def get_channel(conn: Connection, channel_db_id: str) -> dict:
    channel = conn.execute(CHANNEL_SUMMARY + " WHERE id = ?", (channel_db_id,)).fetchone()
    if channel is None:
        raise NotFound(f"Channel {channel_db_id} was not found")
    return dict(channel)


def create_channel(
    conn: Connection, name: str, url: str, channel_id: str | None, tradition: str | None, notes: str | None,
) -> dict | None:
    channel = conn.execute("""
        INSERT INTO channel (id, name, url, channel_id, tradition, notes) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(url) DO NOTHING RETURNING id
    """, (new_id(), name, url, channel_id, tradition, notes)).fetchone()
    return get_channel(conn, channel["id"]) if channel else None


def cached_channel_videos(conn: Connection, channel_db_id: str, limit: int) -> list[dict]:
    return rows(conn, """
        SELECT video_id, title, url, duration_s FROM channel_video
        WHERE channel_db_id = ? ORDER BY rowid LIMIT ?
    """, (channel_db_id, limit))


def replace_channel_videos(conn: Connection, channel_db_id: str, videos: list[dict]) -> None:
    conn.execute("DELETE FROM channel_video WHERE channel_db_id = ?", (channel_db_id,))
    conn.executemany("""
        INSERT INTO channel_video (video_id, channel_db_id, title, url, duration_s, published_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id) DO UPDATE SET channel_db_id = excluded.channel_db_id,
            title = excluded.title, url = excluded.url, duration_s = excluded.duration_s,
            published_at = excluded.published_at, fetched_at = excluded.fetched_at
    """, (
        (video["video_id"], channel_db_id, video["title"], video["url"], video["duration_s"], video.get("published_at"))
        for video in videos
    ))


def require_verse(conn: Connection, verse_id: str) -> Row:
    row = conn.execute("SELECT * FROM verse WHERE id = ?", (verse_id,)).fetchone()
    if row is None:
        raise NotFound(f"Verse {verse_id} was not found")
    return row


def ensure_person(conn: Connection, name: str, takhallus: str | None = None) -> str:
    row = conn.execute("SELECT id FROM person WHERE name = ?", (name,)).fetchone()
    if row:
        if takhallus:
            conn.execute("UPDATE person SET takhallus = coalesce(takhallus, ?) WHERE id = ?", (takhallus, row["id"]))
        return row["id"]
    person_id = new_id()
    conn.execute("INSERT INTO person (id, name, takhallus) VALUES (?, ?, ?)", (person_id, name, takhallus))
    return person_id


def ensure_source(conn: Connection, title: str | None, url: str | None) -> str | None:
    if not title and not url:
        return None
    title = title or url
    url = url or ""
    row = conn.execute("SELECT id FROM source WHERE title = ? AND url = ?", (title, url)).fetchone()
    if row:
        return row["id"]
    source_id = new_id()
    conn.execute("INSERT INTO source (id, title, url) VALUES (?, ?, ?)", (source_id, title, url))
    return source_id


def ensure_work(conn: Connection, title: str, radif: str | None) -> str:
    row = conn.execute(
        """SELECT id, radif FROM work WHERE title = ? AND (radif IS NULL OR ? IS NULL OR radif = ?)
           ORDER BY radif IS NULL, id LIMIT 1""",
        (title, radif, radif),
    ).fetchone()
    if row:
        if row["radif"] is None and radif is not None:
            conn.execute("UPDATE work SET radif = ? WHERE id = ?", (radif, row["id"]))
        return row["id"]
    work_id = new_id()
    conn.execute(
        "INSERT INTO work (id, title, radif) VALUES (?, ?, ?)",
        (work_id, title, radif),
    )
    return work_id


def place_verse(
    conn: Connection, work_id: str, verse_id: str, position: int | None, role: str, source_id: str | None
) -> None:
    if position is None:
        position = conn.execute(
            "SELECT coalesce(max(position), 0) + 1 FROM work_verse WHERE work_id = ?", (work_id,)
        ).fetchone()[0]
    conn.execute(
        "INSERT INTO work_verse (work_id, verse_id, position, role, source_id) VALUES (?, ?, ?, ?, ?)",
        (work_id, verse_id, position, role, source_id),
    )


def add_reading(
    conn: Connection, verse_id: str, kind: str, source_id: str | None,
    roman_lines: list[str], urdu_lines: list[str], make_preferred: bool = False,
    *, hindi_lines: list[str] | None = None,
) -> dict:
    reading_id = new_id()
    conn.execute(
        "INSERT INTO reading (id, verse_id, kind, source_id) VALUES (?, ?, ?, ?)",
        (reading_id, verse_id, kind, source_id),
    )
    conn.executemany(
        "INSERT INTO reading_line (reading_id, line_no, script, text) VALUES (?, ?, ?, ?)",
        (
            (reading_id, number, script, line)
            for script, lines in (("roman", roman_lines), ("ur", urdu_lines), ("hi", hindi_lines or []))
            for number, line in enumerate(lines, start=1)
        ),
    )
    conn.execute(
        """UPDATE verse SET preferred_reading_id = ? WHERE id = ?
           AND (preferred_reading_id IS NULL OR ?)""",
        (reading_id, verse_id, make_preferred),
    )
    return get_reading(conn, reading_id)


def get_reading(conn: Connection, reading_id: str) -> dict:
    reading = conn.execute(
        """SELECT reading.id, reading.kind, source.title AS source_label
           FROM reading LEFT JOIN source ON source.id = reading.source_id WHERE reading.id = ?""",
        (reading_id,),
    ).fetchone()
    return dict(reading) | {"lines": rows(
        conn,
        """SELECT line_no, script, text FROM reading_line WHERE reading_id = ?
           ORDER BY line_no, script""",
        (reading_id,),
    )}


def add_claim(
    conn: Connection, verse_id: str, person_name: str, status: str, rationale: str | None,
    source_id: str | None, stance: str = "supporting", locator: str | None = None,
) -> dict:
    claim_id = new_id()
    conn.execute(
        "INSERT INTO claim (id, verse_id, person_id, status, rationale) VALUES (?, ?, ?, ?, ?)",
        (claim_id, verse_id, ensure_person(conn, person_name), status, rationale),
    )
    if source_id:
        conn.execute(
            """INSERT INTO claim_evidence (id, claim_id, source_id, stance, locator)
               VALUES (?, ?, ?, ?, ?)""",
            (new_id(), claim_id, source_id, stance, locator),
        )
    return get_claim(conn, claim_id)


def get_claim(conn: Connection, claim_id: str) -> dict:
    claim = conn.execute(
        """SELECT claim.id, relation, person.name AS person_name, status, rationale
           FROM claim JOIN person ON person.id = claim.person_id WHERE claim.id = ?""",
        (claim_id,),
    ).fetchone()
    return dict(claim) | {"evidence": rows(
        conn,
        """SELECT source.title AS source_title, nullif(source.url, '') AS url, stance, locator
           FROM claim_evidence JOIN source ON source.id = claim_evidence.source_id
           WHERE claim_id = ? ORDER BY claim_evidence.id""",
        (claim_id,),
    )}


def add_interpretation(conn: Connection, verse_id: str, kind: str, body: str, author: str | None) -> dict:
    return dict(conn.execute(
        """INSERT INTO interpretation (id, verse_id, kind, body, author) VALUES (?, ?, ?, ?, ?)
           RETURNING id, kind, body, author, created_at""",
        (new_id(), verse_id, kind, body, author),
    ).fetchone())


def record_event(conn: Connection, verse_id: str, kind: str, occurred_at: str | None = None) -> None:
    require_verse(conn, verse_id)
    if occurred_at is None:
        conn.execute(
            "INSERT INTO interaction_event (id, verse_id, kind) VALUES (?, ?, ?)",
            (new_id(), verse_id, kind),
        )
    else:
        conn.execute(
            "INSERT INTO interaction_event (id, verse_id, kind, occurred_at) VALUES (?, ?, ?, ?)",
            (new_id(), verse_id, kind, occurred_at),
        )


def activity(conn: Connection, verse_id: str) -> dict:
    row = conn.execute("SELECT * FROM verse_activity WHERE verse_id = ?", (verse_id,)).fetchone()
    if row:
        return {"dil_count": row["dil_count"], "last_visited_at": row["last_visited_at"]}
    return {"dil_count": 0, "last_visited_at": None}


def attach_motif(conn: Connection, verse_id: str, slug: str, label: str) -> None:
    conn.execute("INSERT INTO motif (id, slug, label) VALUES (?, ?, ?) ON CONFLICT(slug) DO NOTHING", (
        new_id(), slug, label,
    ))
    conn.execute(
        """INSERT INTO verse_motif (verse_id, motif_id) SELECT ?, id FROM motif WHERE slug = ?
           ON CONFLICT DO NOTHING""",
        (verse_id, slug),
    )


def verse_motifs(conn: Connection, verse_id: str) -> list[dict]:
    return rows(
        conn,
        """SELECT motif.id, slug, label FROM motif JOIN verse_motif ON motif.id = motif_id
           WHERE verse_id = ? ORDER BY slug""",
        (verse_id,),
    )


RECORDINGS = """
    SELECT occurrence.id AS occurrence_id, recording.id AS recording_id,
        person.name AS performer, recording.title, recording.url, occurrence.role, start_ms, end_ms
    FROM occurrence
    JOIN recording ON recording.id = recording_id
    JOIN performance ON performance.id = performance_id
    JOIN person ON person.id = performer_id
"""


def timestamp_label(milliseconds: int | None) -> str | None:
    if milliseconds is None:
        return None
    minutes, seconds = divmod(milliseconds // 1000, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def verse_recordings(conn: Connection, where: str, identifier: str) -> list[dict]:
    recordings = rows(conn, RECORDINGS + where + " ORDER BY performer, recording_id, seq", (identifier,))
    for recording in recordings:
        recording["timestamp_label"] = timestamp_label(recording["start_ms"])
    return recordings


def add_occurrence(
    conn: Connection, verse_id: str, performer: str, title: str | None, url: str, provider: str,
    external_id: str | None, start_ms: int | None, role: str, note: str | None,
    reading_id: str | None = None,
) -> dict:
    verse = require_verse(conn, verse_id)
    row = conn.execute("SELECT id FROM recording WHERE url = ?", (url,)).fetchone()
    if row:
        recording_id = row["id"]
    else:
        performer_id = ensure_person(conn, performer)
        performance_id, recording_id = new_id(), new_id()
        title = title or verse_work(conn, verse_id).get("title") or performer
        conn.execute(
            "INSERT INTO performance (id, performer_id, title) VALUES (?, ?, ?)",
            (performance_id, performer_id, title),
        )
        conn.execute(
            """INSERT INTO recording (id, performance_id, title, url, provider, external_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (recording_id, performance_id, title, url, provider, external_id),
        )
    sequence = conn.execute(
        "SELECT coalesce(max(seq), 0) + 1 FROM occurrence WHERE recording_id = ?", (recording_id,)
    ).fetchone()[0]
    occurrence_id = new_id()
    conn.execute(
        """INSERT INTO occurrence (id, recording_id, verse_id, reading_id, start_ms, role, seq, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (occurrence_id, recording_id, verse_id, reading_id or verse["preferred_reading_id"], start_ms, role, sequence, note),
    )
    return verse_recordings(conn, " WHERE occurrence.id = ?", occurrence_id)[0]


def verse_work(conn: Connection, verse_id: str) -> dict:
    row = conn.execute(
        """SELECT work.id, title, form, radif, qafiya_family, position, role
           FROM work_verse JOIN work ON work.id = work_id WHERE verse_id = ?
           ORDER BY work_id LIMIT 1""",
        (verse_id,),
    ).fetchone()
    return dict(row) if row else {}


FIRST_LINES = """
    LEFT JOIN reading_line roman ON roman.reading_id = verse.preferred_reading_id
        AND roman.line_no = 1 AND roman.script = 'roman'
    LEFT JOIN reading_line urdu ON urdu.reading_id = verse.preferred_reading_id
        AND urdu.line_no = 1 AND urdu.script = 'ur'
"""


def get_verse(conn: Connection, verse_id: str) -> VerseDetail:
    verse = require_verse(conn, verse_id)
    work = verse_work(conn, verse_id)
    position, role = work.pop("position", None), work.pop("role", None)
    siblings = rows(
        conn,
        """SELECT verse.id, position, role, roman.text AS roman_first_line
           FROM work_verse JOIN verse ON verse.id = verse_id""" + FIRST_LINES +
        " WHERE work_id = ? AND verse.id != ? ORDER BY position",
        (work["id"], verse_id),
    ) if work else []
    readings = conn.execute(
        """SELECT id FROM reading WHERE verse_id = ? ORDER BY id != ?, rowid""",
        (verse_id, verse["preferred_reading_id"]),
    )
    claims = conn.execute(
        """SELECT claim.id FROM claim LEFT JOIN authorship USING (id)
           WHERE claim.verse_id = ? ORDER BY coalesce(priority, 99), claim.rowid""",
        (verse_id,),
    )
    return {
        "id": verse_id,
        "kind": verse["kind"],
        "preferred_reading_id": verse["preferred_reading_id"],
        "work": work or None,
        "position": position,
        "role": role,
        **activity(conn, verse_id),
        "readings": [get_reading(conn, row["id"]) for row in readings],
        "claims": [get_claim(conn, row["id"]) for row in claims],
        "interpretations": rows(conn, """
            SELECT id, kind, body, author, created_at FROM interpretation WHERE verse_id = ?
            ORDER BY created_at, rowid
        """, (verse_id,)),
        "motifs": verse_motifs(conn, verse_id),
        "lexemes": rows(conn, """
            SELECT DISTINCT lexeme.id, headword_roman, headword_ur, origin, gloss, resonance
            FROM lexeme JOIN verse_lexeme ON lexeme.id = lexeme_id
            WHERE verse_id = ? ORDER BY headword_roman
        """, (verse_id,)),
        "recordings": verse_recordings(conn, " WHERE occurrence.verse_id = ?", verse_id),
        "work_siblings": siblings,
    }


def get_summary(conn: Connection, verse_id: str) -> VerseSummary:
    verse = require_verse(conn, verse_id)
    work = verse_work(conn, verse_id)
    author = conn.execute(
        "SELECT person_name, status FROM authorship WHERE verse_id = ? AND priority = 1", (verse_id,)
    ).fetchone()
    lines = rows(conn, """
        SELECT script, text FROM reading_line WHERE reading_id = ? ORDER BY line_no
    """, (verse["preferred_reading_id"],))
    reading_count, recording_count = conn.execute(
        """SELECT (SELECT count(*) FROM reading WHERE verse_id = ?),
                  (SELECT count(DISTINCT recording_id) FROM occurrence WHERE verse_id = ?)""",
        (verse_id, verse_id),
    ).fetchone()
    return {
        "id": verse_id,
        "kind": verse["kind"],
        "roman_lines": [line["text"] for line in lines if line["script"] == "roman"],
        "urdu_lines": [line["text"] for line in lines if line["script"] == "ur"],
        "hindi_lines": [line["text"] for line in lines if line["script"] == "hi"],
        "poet_name": author["person_name"] if author else None,
        "attribution_status": author["status"] if author else None,
        "work_title": work.get("title"),
        "role": work.get("role"),
        "radif": work.get("radif"),
        "motifs": [{"slug": item["slug"], "label": item["label"]} for item in verse_motifs(conn, verse_id)],
        "dil_count": activity(conn, verse_id)["dil_count"],
        "has_variants": reading_count > 1,
        "recording_count": recording_count,
    }


def list_verses(
    conn: Connection, *, motif: str = "", poet: str = "", work_id: str = "", limit: int = 50, offset: int = 0
) -> dict:
    where = """
        FROM verse WHERE
        (? = '' OR EXISTS (SELECT 1 FROM verse_motif JOIN motif ON motif.id = motif_id
                           WHERE verse_id = verse.id AND slug = ?))
        AND (? = '' OR EXISTS (SELECT 1 FROM authorship WHERE verse_id = verse.id
                              AND (person_id = ? OR person_name = ? COLLATE NOCASE)))
        AND (? = '' OR EXISTS (SELECT 1 FROM work_verse WHERE verse_id = verse.id AND work_id = ?))
    """
    filters = (motif, motif, poet, poet, poet, work_id, work_id)
    total = conn.execute("SELECT count(*) " + where, filters).fetchone()[0]
    page = conn.execute(
        "SELECT id " + where + " ORDER BY verse.created_at, verse.rowid LIMIT ? OFFSET ?",
        (*filters, limit, offset),
    ).fetchall()
    return {"items": [get_summary(conn, row["id"]) for row in page], "total": total}


def list_motifs(conn: Connection) -> list[dict]:
    return rows(conn, """
        SELECT motif.id, slug, label, count(verse_id) AS verse_count
        FROM motif LEFT JOIN verse_motif ON motif.id = motif_id GROUP BY motif.id ORDER BY label
    """)


def list_poets(conn: Connection) -> list[dict]:
    return rows(conn, """
        SELECT person.id, name, takhallus, count(DISTINCT verse_id) AS verse_count
        FROM person JOIN authorship ON person.id = person_id
        GROUP BY person.id ORDER BY name
    """)


def list_lexemes(conn: Connection) -> list[dict]:
    entries = rows(conn, "SELECT * FROM lexeme ORDER BY headword_roman")
    for entry in entries:
        entry["verses"] = rows(
            conn,
            """SELECT DISTINCT verse.id, roman.text AS roman_first_line, urdu.text AS urdu_first_line,
                              poet.person_name AS poet_name
               FROM verse JOIN verse_lexeme ON verse.id = verse_lexeme.verse_id
               LEFT JOIN authorship poet ON poet.verse_id = verse.id AND poet.priority = 1""" +
            FIRST_LINES + " WHERE lexeme_id = ? ORDER BY verse.created_at, verse.rowid",
            (entry["id"],),
        )
    return entries


def stats(conn: Connection) -> dict:
    return dict(conn.execute("""
        SELECT (SELECT count(*) FROM verse) AS verses,
               (SELECT count(*) FROM work) AS works,
               (SELECT count(DISTINCT person_id) FROM authorship) AS poets,
               (SELECT count(*) FROM motif) AS motifs,
               (SELECT count(*) FROM lexeme) AS lexemes,
               (SELECT count(*) FROM recording) AS recordings
    """).fetchone())
