from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import re
from sqlite3 import Connection, Row
from uuid import uuid4

# Pydantic needs typing_extensions.TypedDict for response models on Python < 3.12.
from typing_extensions import TypedDict

from .. import youtube
from ..db import atomic

UNKNOWN_PERFORMER = "Unknown performer"


class NotFound(LookupError):
    pass


class VerseSummary(TypedDict):
    id: str
    kind: str
    roman_lines: list[str]
    urdu_lines: list[str]
    hindi_lines: list[str]
    literal: str | None
    poet_name: str | None
    attribution_status: str | None
    work_title: str | None
    role: str | None
    radif: str | None
    motifs: list[dict]
    dil_count: int
    has_variants: bool
    recording_count: int
    language: str
    completeness: str
    lines: dict[str, list[str]]
    work_id: str | None
    position: int | None
    poet_id: str | None


class VerseDetail(TypedDict):
    id: str
    kind: str
    language: str
    completeness: str
    preferred_reading_id: str
    work: dict | None
    position: int | None
    role: str | None
    poet: dict | None
    dil_count: int
    last_visited_at: str | None
    readings: list[dict]
    claims: list[dict]
    interpretations: list[dict]
    motifs: list[dict]
    lexemes: list[dict]
    lexeme_spans: list[dict]
    recordings: list[dict]
    work_siblings: list[dict]


def new_id() -> str:
    return str(uuid4())


def rows(conn: Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params)]


CHANNEL_SUMMARY = """
    SELECT id, name, url, channel_id, tradition, notes, total_video_count AS total_videos, last_synced_at,
           (SELECT count(*) FROM channel_video WHERE channel_db_id = channel.id) AS cached_video_count
    FROM channel
"""


def list_channels(conn: Connection) -> list[dict]:
    return channel_stats(conn, stored_video_verses(conn), include_cache=True)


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
        ON CONFLICT(url) DO NOTHING RETURNING id, name, url, channel_id, tradition, notes
    """, (new_id(), name, url, channel_id, tradition, notes)).fetchone()
    return dict(channel) | {"cached_video_count": 0} if channel else None


VIDEO_INSPECTION_FIELDS = """
    coalesce(channel_video.inspected_at, video_inspection.inspected_at) AS inspected_at,
    coalesce(channel_video.subtitle_languages, video_inspection.subtitle_languages) AS subtitle_languages,
    max(coalesce(channel_video.segment_count, video_inspection.segment_count),
        coalesce(video_inspection.segment_count, channel_video.segment_count)) AS segment_count
"""


def list_channel_videos(conn: Connection, channel_db_id: str, limit: int = 50, q: str = "") -> list[dict]:
    if not 1 <= limit <= 2000:
        raise ValueError("The video limit must be between 1 and 2000")
    videos = rows(conn, f"""
        SELECT channel_video.video_id, channel_video.title, channel_video.url, duration_s,
               {VIDEO_INSPECTION_FIELDS}
        FROM channel_video LEFT JOIN video_inspection USING (video_id)
        WHERE channel_db_id = ? AND (? = '' OR instr(lower(channel_video.title), lower(?)) > 0)
        ORDER BY channel_video.rowid LIMIT ?
    """, (channel_db_id, q, q, limit))
    if not videos:
        return videos
    stored = stored_video_verses(conn)
    for video in videos:
        languages = video["subtitle_languages"]
        video.update(
            duration_label=youtube.video_duration_label(video["duration_s"]),
            inspected=video.pop("inspected_at") is not None,
            transcribed=(video["segment_count"] or 0) > 0,
            subtitle_languages=languages.split(",") if languages else [],
            stored_verse_count=len(stored.get(video["video_id"], ())),
        )
    return videos


def upsert_channel_videos(conn: Connection, channel_db_id: str, videos: list[dict]) -> None:
    conn.executemany("""
        INSERT INTO channel_video (video_id, channel_db_id, title, url, duration_s, published_at,
                                   inspected_at, subtitle_languages, segment_count)
        SELECT ?, ?, ?, ?, ?, ?, inspected_at, subtitle_languages, segment_count
        FROM (SELECT ? AS video_id) LEFT JOIN video_inspection USING (video_id) WHERE true
        ON CONFLICT(video_id) DO UPDATE SET channel_db_id = excluded.channel_db_id,
            title = excluded.title, url = excluded.url, duration_s = excluded.duration_s,
            published_at = coalesce(excluded.published_at, channel_video.published_at), fetched_at = excluded.fetched_at,
            inspected_at = coalesce(channel_video.inspected_at, excluded.inspected_at),
            subtitle_languages = coalesce(channel_video.subtitle_languages, excluded.subtitle_languages),
            segment_count = coalesce(channel_video.segment_count, excluded.segment_count)
    """, (
        (video["video_id"], channel_db_id, video["title"], video["url"], video["duration_s"],
         video.get("published_at"), video["video_id"])
        for video in videos
    ))


def replace_channel_videos(conn: Connection, channel_db_id: str, videos: list[dict]) -> None:
    # A limited refresh replaces the preview cache. A full catalog is kept intact.
    channel = get_channel(conn, channel_db_id)
    if channel["last_synced_at"] is None:
        video_ids = {video["video_id"] for video in videos}
        obsolete = [row["video_id"] for row in conn.execute(
            "SELECT video_id FROM channel_video WHERE channel_db_id = ?", (channel_db_id,)
        ) if row["video_id"] not in video_ids]
        conn.executemany("DELETE FROM channel_video WHERE video_id = ?", ((video_id,) for video_id in obsolete))
    upsert_channel_videos(conn, channel_db_id, videos)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_video_inspection(conn: Connection, payload: dict) -> None:
    channel_id, channel_url = payload.get("channel_id"), payload.get("channel_url")
    if channel_url:
        try:
            channel_url, id_from_url = youtube.channel_location(channel_url)
        except ValueError:
            pass
        else:
            channel_id = channel_id or id_from_url
    with atomic(conn):
        indexed_channel = conn.execute("""
            SELECT coalesce(channel.channel_id, channel.id) AS channel_id, channel.url
            FROM channel_video JOIN channel ON channel.id = channel_video.channel_db_id WHERE video_id = ?
        """, (payload["video_id"],)).fetchone()
        if indexed_channel:
            channel_id = channel_id or indexed_channel["channel_id"]
            channel_url = channel_url or indexed_channel["url"]
        inspection = conn.execute("""
            INSERT INTO video_inspection (video_id, channel_id, channel_url, title, subtitle_languages,
                                          segment_count, inspected_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(video_id) DO UPDATE SET
                channel_id = coalesce(excluded.channel_id, video_inspection.channel_id),
                channel_url = coalesce(excluded.channel_url, video_inspection.channel_url),
                title = coalesce(excluded.title, video_inspection.title),
                subtitle_languages = excluded.subtitle_languages, segment_count = excluded.segment_count,
                inspected_at = excluded.inspected_at
            RETURNING inspected_at, subtitle_languages, segment_count, video_id
        """, (payload["video_id"], channel_id, channel_url, payload.get("title"),
              ",".join(payload["subtitle_languages"]), len(payload["segments"]), utc_now())).fetchone()
        conn.execute("""
            UPDATE channel_video SET inspected_at = ?, subtitle_languages = ?, segment_count = ? WHERE video_id = ?
        """, tuple(inspection))


def sync_channel_catalog(conn: Connection, channel_id: str, *, runner: youtube.Runner | None = None) -> dict:
    channel = get_channel(conn, channel_id)
    videos = youtube.fetch_channel_videos(channel["url"], limit=None, runner=runner)
    with atomic(conn):
        upsert_channel_videos(conn, channel_id, videos)
        conn.execute("""
            UPDATE channel SET total_video_count = ?, last_synced_at = ? WHERE id = ?
        """, (len(videos), utc_now(), channel_id))
        updated, = channel_stats(conn, stored_video_verses(conn), channel_id)
    return updated


def sync_all_channels(conn: Connection) -> dict:
    channels = rows(conn, "SELECT id, name FROM channel ORDER BY name COLLATE NOCASE, id")
    errors = []
    for channel in channels:
        try:
            sync_channel_catalog(conn, channel["id"])
        except (ValueError, youtube.YouTubeError) as error:
            errors.append({"channel_id": channel["id"], "name": channel["name"], "error": str(error)})
    with atomic(conn, write=False):
        result = dashboard_stats(conn)
    if errors:
        result["sync_errors"] = errors
    return result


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
    *, relation: str = "authorship",
) -> dict:
    claim_id = new_id()
    conn.execute(
        "INSERT INTO claim (id, verse_id, person_id, status, rationale, relation) VALUES (?, ?, ?, ?, ?, ?)",
        (claim_id, verse_id, ensure_person(conn, person_name), status, rationale, relation),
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
    SELECT occurrence.id AS occurrence_id, recording.id AS recording_id, performance.id AS performance_id,
        occurrence.verse_id, occurrence.reading_id, reading.kind AS reading_kind,
        person.name AS performer, performer_id, recording.title, recording.title AS recording_title,
        recording.url, recording.provider, recording.external_id, recording.duration_ms,
        performance.title AS performance_title, performance.date, performance.venue,
        performance.notes AS performance_notes,
        occurrence.seq, occurrence.role, start_ms, end_ms, occurrence.note, occurrence.bayaan,
        occurrence.bayaan_ms, occurrence.movement, occurrence.sung_lines, occurrence.callback_work_id,
        (SELECT title FROM work WHERE work.id = occurrence.callback_work_id) AS callback_work_title
    FROM occurrence
    LEFT JOIN reading ON reading.id = occurrence.reading_id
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
        recording["bayaan_label"] = timestamp_label(recording["bayaan_ms"])
    return recordings


def recording_for_url(conn: Connection, url: str, performer: str | None = None) -> str | None:
    row = conn.execute("""
        SELECT recording.id, performance.id AS performance_id, person.name
        FROM recording JOIN performance ON performance.id = performance_id
        JOIN person ON person.id = performer_id WHERE recording.url = ?
    """, (url,)).fetchone()
    if not row:
        return None
    if row["name"] == UNKNOWN_PERFORMER and performer and performer != UNKNOWN_PERFORMER:
        conn.execute("UPDATE performance SET performer_id = ? WHERE id = ?",
                     (ensure_person(conn, performer), row["performance_id"]))
    return row["id"]


def add_occurrence(
    conn: Connection, verse_id: str, performer: str, title: str | None, url: str, provider: str,
    external_id: str | None, start_ms: int | None, role: str, note: str | None,
    reading_id: str | None = None, *, detail: bool = True,
) -> dict | None:
    verse = require_verse(conn, verse_id)
    recording_id = recording_for_url(conn, url, performer)
    if not recording_id:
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
    return verse_recordings(conn, " WHERE occurrence.id = ?", occurrence_id)[0] if detail else None


WORK_FIELDS = "work.id, title, form, work.language, radif, qafiya_family, behr, story, source_url"


def verse_work(conn: Connection, verse_id: str) -> dict:
    row = conn.execute(
        f"""SELECT {WORK_FIELDS}, position, role
           FROM work_verse JOIN work ON work.id = work_id WHERE verse_id = ?
           ORDER BY work_id LIMIT 1""",
        (verse_id,),
    ).fetchone()
    return dict(row) if row else {}


FIRST_LINES = """
    LEFT JOIN reading_line hindi ON hindi.reading_id = verse.preferred_reading_id
        AND hindi.line_no = 1 AND hindi.script = 'hi'
    LEFT JOIN reading_line roman ON roman.reading_id = verse.preferred_reading_id
        AND roman.line_no = 1 AND roman.script = 'roman'
    LEFT JOIN reading_line urdu ON urdu.reading_id = verse.preferred_reading_id
        AND urdu.line_no = 1 AND urdu.script = 'ur'
"""


def reading_lines(conn: Connection, reading_id: str | None) -> dict[str, list[str]]:
    """Every line of a reading, grouped by script in line order."""
    lines: dict[str, list[str]] = {"hi": [], "roman": [], "ur": []}
    for row in conn.execute(
        "SELECT script, text FROM reading_line WHERE reading_id = ? ORDER BY line_no", (reading_id,)
    ):
        lines.setdefault(row["script"], []).append(row["text"])
    return lines


PERSON_FIELDS = "id, name, takhallus, lifespan, place, tradition, capsule, variants"


def person_capsule(conn: Connection, person_id: str | None) -> dict | None:
    row = conn.execute(f"SELECT {PERSON_FIELDS} FROM person WHERE id = ?", (person_id,)).fetchone()
    if row is None:
        return None
    capsule = dict(row)
    try:
        capsule["variants"] = json.loads(capsule["variants"] or "[]")
    except json.JSONDecodeError:
        capsule["variants"] = []
    return capsule


def verse_poet(conn: Connection, verse_id: str) -> dict | None:
    row = conn.execute(
        "SELECT person_id FROM authorship WHERE verse_id = ? AND priority = 1", (verse_id,)
    ).fetchone()
    return person_capsule(conn, row["person_id"]) if row else None


def verse_lexeme_spans(conn: Connection, verse_id: str) -> list[dict]:
    """Glossary spans as character offsets into the stored line text, for inline underlining."""
    return rows(conn, """
        SELECT verse_lexeme.reading_id, line_no, script, start_char, end_char, lexeme_id, sense_id,
               headword_roman, headword_ur, headword_hi, lexeme.gloss, resonance, origin
        FROM verse_lexeme JOIN lexeme ON lexeme.id = lexeme_id JOIN reading ON reading.id = verse_lexeme.reading_id
        WHERE verse_lexeme.verse_id = ?
        ORDER BY reading.rowid, line_no, script, start_char, lexeme_id
    """, (verse_id,))


def work_siblings(conn: Connection, work_id: str, verse_id: str | None = None) -> list[dict]:
    siblings = rows(
        conn,
        """SELECT verse.id, position, role, verse.language, verse.completeness, verse.preferred_reading_id,
                  hindi.text AS hindi_first_line, roman.text AS roman_first_line, urdu.text AS urdu_first_line,
                  (SELECT count(DISTINCT recording_id) FROM occurrence WHERE occurrence.verse_id = verse.id)
                      AS recording_count
           FROM work_verse JOIN verse ON verse.id = verse_id""" + FIRST_LINES +
        " WHERE work_id = ? AND verse.id IS NOT ? ORDER BY position",
        (work_id, verse_id),
    )
    for sibling in siblings:
        sibling["lines"] = reading_lines(conn, sibling.pop("preferred_reading_id"))
    return siblings


def get_verse(conn: Connection, verse_id: str, *, siblings: bool = True) -> VerseDetail:
    verse = require_verse(conn, verse_id)
    work = verse_work(conn, verse_id)
    position, role = work.pop("position", None), work.pop("role", None)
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
        "language": verse["language"],
        "completeness": verse["completeness"],
        "preferred_reading_id": verse["preferred_reading_id"],
        "work": work or None,
        "position": position,
        "role": role,
        "poet": verse_poet(conn, verse_id),
        **activity(conn, verse_id),
        "readings": [get_reading(conn, row["id"]) for row in readings],
        "claims": [get_claim(conn, row["id"]) for row in claims],
        "interpretations": rows(conn, """
            SELECT id, kind, body, author, created_at FROM interpretation WHERE verse_id = ?
            ORDER BY created_at, rowid
        """, (verse_id,)),
        "motifs": verse_motifs(conn, verse_id),
        "lexemes": rows(conn, """
            SELECT DISTINCT lexeme.*
            FROM lexeme JOIN verse_lexeme ON lexeme.id = lexeme_id
            WHERE verse_id = ? ORDER BY headword_roman
        """, (verse_id,)),
        "lexeme_spans": verse_lexeme_spans(conn, verse_id),
        "recordings": verse_recordings(conn, " WHERE occurrence.verse_id = ?", verse_id),
        "work_siblings": work_siblings(conn, work["id"], verse_id) if work and siblings else [],
    }


def get_summary(conn: Connection, verse_id: str) -> VerseSummary:
    verse = require_verse(conn, verse_id)
    work = verse_work(conn, verse_id)
    author = conn.execute(
        "SELECT person_id, person_name, status FROM authorship WHERE verse_id = ? AND priority = 1", (verse_id,)
    ).fetchone()
    lines = reading_lines(conn, verse["preferred_reading_id"])
    extras = conn.execute("""
        SELECT (SELECT count(*) FROM reading WHERE verse_id = :id) AS reading_count,
               (SELECT count(DISTINCT recording_id) FROM occurrence WHERE verse_id = :id) AS recording_count,
               (SELECT body FROM interpretation WHERE verse_id = :id AND kind = 'literal'
                ORDER BY created_at, rowid LIMIT 1) AS literal
    """, {"id": verse_id}).fetchone()
    return {
        "id": verse_id,
        "kind": verse["kind"],
        "language": verse["language"],
        "completeness": verse["completeness"],
        "roman_lines": lines["roman"],
        "urdu_lines": lines["ur"],
        "hindi_lines": lines["hi"],
        "lines": lines,
        "poet_id": author["person_id"] if author else None,
        "poet_name": author["person_name"] if author else None,
        "attribution_status": author["status"] if author else None,
        "work_id": work.get("id"),
        "work_title": work.get("title"),
        "position": work.get("position"),
        "role": work.get("role"),
        "radif": work.get("radif"),
        "motifs": [{"slug": item["slug"], "label": item["label"]} for item in verse_motifs(conn, verse_id)],
        "dil_count": activity(conn, verse_id)["dil_count"],
        "has_variants": extras["reading_count"] > 1,
        "recording_count": extras["recording_count"],
        "literal": extras["literal"],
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
            """SELECT DISTINCT verse.id, hindi.text AS hindi_first_line,
                              roman.text AS roman_first_line, urdu.text AS urdu_first_line,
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


def stored_video_verses(conn: Connection) -> dict[str, set[str]]:
    known_videos = {row["video_id"] for row in conn.execute("""
        SELECT video_id FROM channel_video UNION SELECT video_id FROM video_inspection
    """)}
    stored = defaultdict(set)
    for recording in conn.execute("""
        SELECT DISTINCT recording.url, recording.provider, recording.external_id, occurrence.verse_id
        FROM recording JOIN occurrence ON occurrence.recording_id = recording.id
    """):
        url_id = youtube.extract_video_id(recording["url"])
        if url_id:
            stored[url_id].add(recording["verse_id"])
        external_id = recording["external_id"]
        if external_id and (external_id in known_videos or recording["provider"] == "youtube"):
            stored[external_id].add(recording["verse_id"])
    return stored


def channel_stats(
    conn: Connection, stored: dict[str, set[str]], channel_db_id: str | None = None, *, include_cache: bool = False,
) -> list[dict]:
    videos_by_channel = defaultdict(list)
    for video in conn.execute(f"""
        WITH membership AS (
            SELECT channel_db_id, video_id FROM channel_video
            UNION
            SELECT channel.id, video_inspection.video_id FROM video_inspection
            JOIN channel ON video_inspection.channel_id IN (channel.id, channel.channel_id)
                         OR video_inspection.channel_url = channel.url
        )
        SELECT membership.channel_db_id, membership.video_id, channel_video.video_id IS NOT NULL AS indexed,
               channel_video.duration_s, {VIDEO_INSPECTION_FIELDS}
        FROM membership
        LEFT JOIN channel_video ON channel_video.video_id = membership.video_id
                               AND channel_video.channel_db_id = membership.channel_db_id
        LEFT JOIN video_inspection ON video_inspection.video_id = membership.video_id
        WHERE membership.channel_db_id = coalesce(?, membership.channel_db_id)
    """, (channel_db_id,)):
        videos_by_channel[video["channel_db_id"]].append(video)

    channels = rows(conn, """
        SELECT id, name, url, channel_id, tradition, total_video_count AS total_videos, last_synced_at, notes
        FROM channel WHERE id = coalesce(?, id) ORDER BY name COLLATE NOCASE, id
    """, (channel_db_id,))
    for channel in channels:
        videos = videos_by_channel[channel["id"]]
        saved = [stored[video["video_id"]] for video in videos if video["video_id"] in stored]
        channel.update(
            indexed_videos=sum(video["indexed"] for video in videos),
            inspected_videos=sum(video["inspected_at"] is not None for video in videos),
            transcribed_videos=sum((video["segment_count"] or 0) > 0 for video in videos),
            stored_videos=len(saved),
            stored_verses=len(set().union(*saved)),
            total_duration_s=sum(video["duration_s"] or 0 for video in videos),
        )
        if include_cache:
            channel["cached_video_count"] = channel["indexed_videos"]
        else:
            del channel["notes"]
    return channels


def dashboard_stats(conn: Connection) -> dict:
    stored = stored_video_verses(conn)
    channels = channel_stats(conn, stored)
    overview = stats(conn) | dict(conn.execute("""
        WITH inspections AS (
            SELECT video_id, inspected_at, segment_count FROM channel_video
            UNION ALL
            SELECT video_id, inspected_at, segment_count FROM video_inspection
        )
        SELECT (SELECT count(DISTINCT performer_id) FROM performance
                JOIN person ON person.id = performer_id WHERE person.name != ?) AS performers,
               (SELECT count(*) FROM occurrence) AS occurrences,
               (SELECT count(*) FROM interpretation WHERE kind = 'personal') AS reflections,
               (SELECT count(*) FROM interaction_event WHERE kind = 'dil') AS total_dil,
               (SELECT count(*) FROM verse_activity WHERE last_visited_at IS NOT NULL) AS visited_verses,
               count(DISTINCT video_id) FILTER (WHERE inspected_at IS NOT NULL) AS inspected_videos,
               count(DISTINCT video_id) FILTER (WHERE segment_count > 0) AS transcribed_videos
        FROM inspections
    """, (UNKNOWN_PERFORMER,)).fetchone())
    overview.update(
        unvisited_verses=overview["verses"] - overview["visited_verses"],
        channels=len(channels),
        total_channel_videos=sum(channel["total_videos"] if channel["total_videos"] is not None
                                 else channel["indexed_videos"] for channel in channels),
        indexed_channel_videos=sum(channel["indexed_videos"] for channel in channels),
        stored_videos=len(stored),
    )
    scripts = dict(conn.execute("""
        SELECT count(*) FILTER (WHERE urdu) AS urdu, count(*) FILTER (WHERE hindi) AS hindi,
               count(*) FILTER (WHERE roman) AS roman, count(*) FILTER (WHERE urdu + hindi + roman > 1) AS multilingual
        FROM (
            SELECT max(script = 'ur') AS urdu, max(script = 'hi') AS hindi, max(script = 'roman') AS roman
            FROM reading JOIN reading_line ON reading.id = reading_line.reading_id GROUP BY verse_id
        )
    """).fetchone())
    coverage = dict(conn.execute("""
        SELECT count(DISTINCT verse_id) FILTER (WHERE kind = 'literal') AS with_literal,
               count(DISTINCT verse_id) FILTER (WHERE kind = 'haqiqi') AS with_haqiqi,
               count(DISTINCT verse_id) FILTER (WHERE kind = 'majazi') AS with_majazi,
               count(DISTINCT verse_id) FILTER (WHERE kind = 'personal') AS with_personal_note,
               (SELECT count(DISTINCT verse_id) FROM occurrence) AS with_recording,
               (SELECT count(*) FROM (SELECT verse_id FROM reading GROUP BY verse_id HAVING count(*) > 1))
                   AS with_variants,
               (SELECT count(DISTINCT verse_id) FROM verse_lexeme) AS with_lughat
        FROM interpretation
    """).fetchone())
    attribution = rows(conn, """
        SELECT coalesce(authorship.status, 'unattributed') AS status, count(*) AS count
        FROM verse LEFT JOIN authorship ON authorship.verse_id = verse.id AND priority = 1
        GROUP BY coalesce(authorship.status, 'unattributed') ORDER BY count DESC, status
    """)
    top_poets = rows(conn, """
        SELECT person_name AS name, count(DISTINCT verse_id) AS verse_count
        FROM authorship GROUP BY person_id ORDER BY verse_count DESC, name COLLATE NOCASE, person_id LIMIT 10
    """)
    top_motifs = rows(conn, """
        SELECT slug, label, count(verse_id) AS verse_count FROM motif
        JOIN verse_motif ON motif.id = motif_id GROUP BY motif.id ORDER BY verse_count DESC, slug LIMIT 10
    """)
    most_loved = rows(conn, """
        WITH activity AS (
            SELECT verse_id, count(*) FILTER (WHERE kind = 'dil') AS dil_count,
                   count(*) FILTER (WHERE kind IN ('visit', 'listen', 'annotate')) AS visits
            FROM interaction_event GROUP BY verse_id HAVING dil_count > 0
        )
        SELECT verse.id, coalesce(hindi.text, roman.text, urdu.text, '') AS first_line,
               authorship.person_name AS poet_name, activity.dil_count, activity.visits
        FROM activity JOIN verse ON verse.id = activity.verse_id
        LEFT JOIN authorship ON authorship.verse_id = verse.id AND priority = 1
    """ + FIRST_LINES + """
        ORDER BY dil_count DESC, visits DESC, verse.created_at, verse.id LIMIT 10
    """)
    return {
        "overview": overview, "channels": channels, "scripts": scripts, "coverage": coverage,
        "attribution": attribution, "top_poets": top_poets, "top_motifs": top_motifs, "most_loved": most_loved,
    }


# Poem-first and mehfil-first reading

def excerpt(text: str | None, limit: int = 180) -> str | None:
    if not text or len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(" ,;:—-")
    return cut + "…"


def require_work(conn: Connection, work_id: str) -> Row:
    row = conn.execute(f"SELECT {WORK_FIELDS} FROM work WHERE id = ?", (work_id,)).fetchone()
    if row is None:
        raise NotFound(f"Work {work_id} was not found")
    return row


def work_poet(conn: Connection, work_id: str) -> dict | None:
    """The poet credited first on most of a work's verses."""
    row = conn.execute("""
        SELECT authorship.person_id FROM work_verse
        JOIN authorship ON authorship.verse_id = work_verse.verse_id AND priority = 1
        WHERE work_id = ? GROUP BY authorship.person_id
        ORDER BY count(*) DESC, min(work_verse.position), authorship.person_id LIMIT 1
    """, (work_id,)).fetchone()
    return person_capsule(conn, row["person_id"]) if row else None


def work_recordings(conn: Connection, work_id: str) -> list[dict]:
    recordings = rows(conn, """
        SELECT recording.id AS recording_id, recording.title, recording.url, recording.provider,
               recording.external_id, recording.duration_ms, performance.id AS performance_id,
               person.name AS performer, performance.date, performance.venue,
               count(occurrence.id) AS occurrence_count, min(occurrence.start_ms) AS first_start_ms
        FROM occurrence
        JOIN recording ON recording.id = occurrence.recording_id
        JOIN performance ON performance.id = recording.performance_id
        JOIN person ON person.id = performance.performer_id
        WHERE occurrence.verse_id IN (SELECT verse_id FROM work_verse WHERE work_id = :work)
           OR occurrence.callback_work_id = :work
        GROUP BY recording.id ORDER BY occurrence_count DESC, recording.rowid
    """, {"work": work_id})
    for recording in recordings:
        recording["first_timestamp_label"] = timestamp_label(recording["first_start_ms"])
    return recordings


def poet_brief(capsule: dict | None) -> dict | None:
    return {key: capsule[key] for key in ("id", "name", "takhallus")} if capsule else None


def list_works(conn: Connection) -> list[dict]:
    works = rows(conn, f"""
        SELECT {WORK_FIELDS}, (SELECT count(*) FROM work_verse WHERE work_id = work.id) AS verse_count
        FROM work ORDER BY title COLLATE NOCASE, id
    """)
    for work in works:
        work["story_excerpt"] = excerpt(work.pop("story"))
        work["poet"] = poet_brief(work_poet(conn, work["id"]))
        work["recordings"] = work_recordings(conn, work["id"])
        work["recording_count"] = len(work["recordings"])
        first = conn.execute("""
            SELECT verse.id, verse.preferred_reading_id, verse.completeness, verse.language, position, role
            FROM work_verse JOIN verse ON verse.id = verse_id WHERE work_id = ? ORDER BY position LIMIT 1
        """, (work["id"],)).fetchone()
        work["preview"] = None if first is None else {
            "verse_id": first["id"], "position": first["position"], "role": first["role"],
            "language": first["language"], "completeness": first["completeness"],
            "lines": reading_lines(conn, first["preferred_reading_id"]),
        }
    return works


def get_work(conn: Connection, work_id: str) -> dict:
    work = dict(require_work(conn, work_id))
    placements = conn.execute(
        "SELECT verse_id, position, role FROM work_verse WHERE work_id = ? ORDER BY position", (work_id,)
    ).fetchall()
    verses = []
    for placement in placements:
        verse = get_verse(conn, placement["verse_id"], siblings=False)
        # A verse can sit in more than one work; report its place in this one.
        verse.update(position=placement["position"], role=placement["role"])
        verses.append(verse)
    recordings = work_recordings(conn, work_id)
    return work | {
        "poet": work_poet(conn, work_id),
        "verse_count": len(verses),
        "recording_count": len(recordings),
        "recordings": recordings,
        "verses": verses,
    }


def recording_voices(conn: Connection, recording_id: str) -> tuple[dict, list[dict]]:
    """Distinct poets and languages heard in a recording, and the works it is built on."""
    poets: dict[str, dict] = {}
    languages: dict[str, dict] = {}
    unattributed = 0
    for row in conn.execute("""
        SELECT occurrence.verse_id, verse.language, authorship.person_id, person.name, person.takhallus
        FROM occurrence JOIN verse ON verse.id = occurrence.verse_id
        LEFT JOIN authorship ON authorship.verse_id = verse.id AND authorship.priority = 1
        LEFT JOIN person ON person.id = authorship.person_id
        WHERE occurrence.recording_id = ? ORDER BY occurrence.seq
    """, (recording_id,)):
        language = languages.setdefault(row["language"], {"language": row["language"], "occurrence_count": 0})
        language["occurrence_count"] += 1
        if row["person_id"] is None:
            unattributed += 1
            continue
        poet = poets.setdefault(row["person_id"], {
            "id": row["person_id"], "name": row["name"], "takhallus": row["takhallus"],
            "occurrence_count": 0, "verse_ids": set(), "languages": [],
        })
        poet["occurrence_count"] += 1
        poet["verse_ids"].add(row["verse_id"])
        if row["language"] not in poet["languages"]:
            poet["languages"].append(row["language"])
    for poet in poets.values():
        poet["verse_count"] = len(poet.pop("verse_ids"))
    anchors = rows(conn, """
        SELECT work.id, work.title, work.form, work.language, min(occurrence.seq) AS first_seq,
               min(occurrence.start_ms) AS first_start_ms, count(occurrence.id) AS occurrence_count
        FROM occurrence JOIN work_verse ON work_verse.verse_id = occurrence.verse_id
        JOIN work ON work.id = work_verse.work_id
        WHERE occurrence.recording_id = ? GROUP BY work.id ORDER BY first_seq
    """, (recording_id,))
    for anchor in anchors:
        anchor["poet"] = poet_brief(work_poet(conn, anchor["id"]))
        anchor["first_timestamp_label"] = timestamp_label(anchor["first_start_ms"])
    voices = {
        "poets": list(poets.values()), "languages": list(languages.values()),
        "unattributed_count": unattributed,
    }
    return voices, anchors


RECORDING_FIELDS = """
    SELECT recording.id, recording.title, recording.url, recording.provider, recording.external_id,
           recording.duration_ms, performance.id AS performance_id, performance.title AS performance_title,
           performance.performer_id, person.name AS performer, performance.date, performance.venue,
           performance.notes
    FROM recording JOIN performance ON performance.id = recording.performance_id
    JOIN person ON person.id = performance.performer_id
"""


def list_recordings(conn: Connection) -> list[dict]:
    recordings = rows(conn, RECORDING_FIELDS + " ORDER BY recording.rowid")
    for recording in recordings:
        counts = conn.execute("""
            SELECT count(*) AS occurrences, count(DISTINCT verse_id) AS verses FROM occurrence WHERE recording_id = ?
        """, (recording["id"],)).fetchone()
        voices, anchors = recording_voices(conn, recording["id"])
        recording.update(
            duration_label=timestamp_label(recording["duration_ms"]),
            occurrence_count=counts["occurrences"], verse_count=counts["verses"],
            poets=[{"id": poet["id"], "name": poet["name"]} for poet in voices["poets"]],
            languages=[language["language"] for language in voices["languages"]],
            anchor_works=[{"id": work["id"], "title": work["title"]} for work in anchors],
        )
    return recordings


def get_recording(conn: Connection, recording_id: str) -> dict:
    recording = conn.execute(RECORDING_FIELDS + " WHERE recording.id = ?", (recording_id,)).fetchone()
    if recording is None:
        raise NotFound(f"Recording {recording_id} was not found")
    recording = dict(recording)
    voices, anchors = recording_voices(conn, recording_id)
    occurrences = rows(conn, """
        SELECT occurrence.id AS occurrence_id, occurrence.verse_id, occurrence.reading_id,
               reading.kind AS reading_kind, seq, role, start_ms, end_ms, note, bayaan, bayaan_ms, movement,
               sung_lines, callback_work_id, parent_occurrence_id,
               (SELECT title FROM work WHERE work.id = callback_work_id) AS callback_work_title
        FROM occurrence LEFT JOIN reading ON reading.id = occurrence.reading_id
        WHERE recording_id = ? ORDER BY seq
    """, (recording_id,))
    verses: dict[str, VerseDetail] = {}
    for occurrence in occurrences:
        verse_id = occurrence["verse_id"]
        if verse_id not in verses:
            verses[verse_id] = get_verse(conn, verse_id, siblings=False)
        occurrence.update(
            timestamp_label=timestamp_label(occurrence["start_ms"]),
            bayaan_label=timestamp_label(occurrence["bayaan_ms"]),
            verse=verses[verse_id],
        )
    return recording | {
        "duration_label": timestamp_label(recording["duration_ms"]),
        "voices": voices,
        "anchor_works": anchors,
        "occurrence_count": len(occurrences),
        "occurrences": occurrences,
    }


def require_person(conn: Connection, person_id: str) -> dict:
    row = conn.execute(
        "SELECT id FROM person WHERE id = ? OR name = ? COLLATE NOCASE ORDER BY id != ? LIMIT 1",
        (person_id, person_id, person_id),
    ).fetchone()
    if row is None:
        raise NotFound(f"Person {person_id} was not found")
    return person_capsule(conn, row["id"])


def get_person(conn: Connection, person_id: str) -> dict:
    person = require_person(conn, person_id)
    person_id = person["id"]
    works = rows(conn, f"""
        SELECT {WORK_FIELDS}, count(DISTINCT work_verse.verse_id) AS verse_count
        FROM work JOIN work_verse ON work_verse.work_id = work.id
        JOIN authorship ON authorship.verse_id = work_verse.verse_id AND priority = 1 AND person_id = ?
        GROUP BY work.id ORDER BY title COLLATE NOCASE, work.id
    """, (person_id,))
    for work in works:
        work["story_excerpt"] = excerpt(work.pop("story"))
    verse_ids = [row["verse_id"] for row in conn.execute("""
        SELECT authorship.verse_id FROM authorship JOIN verse ON verse.id = authorship.verse_id
        LEFT JOIN work_verse ON work_verse.verse_id = verse.id
        LEFT JOIN work ON work.id = work_verse.work_id
        WHERE person_id = ? AND priority = 1
        GROUP BY verse.id
        ORDER BY min(work.title) IS NULL, min(work.title) COLLATE NOCASE, min(work_verse.position),
                 verse.created_at, verse.rowid
    """, (person_id,))]
    other_claims = rows(conn, """
        SELECT claim.verse_id, claim.status, claim.relation, claim.rationale FROM claim
        WHERE person_id = ? AND NOT EXISTS (
            SELECT 1 FROM authorship WHERE authorship.verse_id = claim.verse_id
            AND authorship.priority = 1 AND authorship.person_id = claim.person_id
        ) ORDER BY claim.rowid
    """, (person_id,))
    for claim in other_claims:
        claim["verse"] = get_summary(conn, claim["verse_id"])
    performances = rows(conn, """
        SELECT recording.id AS recording_id, recording.title, recording.url, performance.date, performance.venue,
               (SELECT count(*) FROM occurrence WHERE recording_id = recording.id) AS occurrence_count
        FROM recording JOIN performance ON performance.id = recording.performance_id
        WHERE performance.performer_id = ? ORDER BY recording.rowid
    """, (person_id,))
    return person | {
        "verse_count": len(verse_ids),
        "works": works,
        "verses": [get_summary(conn, verse_id) for verse_id in verse_ids],
        "other_claims": other_claims,
        "performances": performances,
    }


def get_lexeme(conn: Connection, lexeme_id: str) -> dict:
    lexeme = conn.execute("SELECT * FROM lexeme WHERE id = ?", (lexeme_id,)).fetchone()
    if lexeme is None:
        raise NotFound(f"Lexeme {lexeme_id} was not found")
    spans_by_verse = defaultdict(list)
    for span in rows(conn, """
        SELECT verse_lexeme.verse_id, verse_lexeme.reading_id, verse_lexeme.line_no, verse_lexeme.script,
               start_char, end_char, sense_id, reading.kind AS reading_kind,
               substr(reading_line.text, start_char + 1, end_char - start_char) AS text
        FROM verse_lexeme JOIN verse ON verse.id = verse_lexeme.verse_id
        JOIN reading ON reading.id = verse_lexeme.reading_id
        JOIN reading_line ON reading_line.reading_id = verse_lexeme.reading_id
            AND reading_line.line_no = verse_lexeme.line_no AND reading_line.script = verse_lexeme.script
        WHERE lexeme_id = ?
        ORDER BY verse.created_at, verse.rowid, reading.rowid, verse_lexeme.line_no, verse_lexeme.script, start_char
    """, (lexeme_id,)):
        spans_by_verse[span.pop("verse_id")].append(span)
    concordance = []
    for verse_id, spans in spans_by_verse.items():
        concordance.append(get_summary(conn, verse_id) | {"spans": spans})
    return dict(lexeme) | {
        "aliases": rows(conn, "SELECT script, text FROM lexeme_alias WHERE lexeme_id = ? ORDER BY script, text",
                        (lexeme_id,)),
        "senses": rows(conn, "SELECT id, gloss, notes FROM sense WHERE lexeme_id = ? ORDER BY rowid", (lexeme_id,)),
        "verse_count": len(concordance),
        "poets": sorted({verse["poet_name"] for verse in concordance if verse["poet_name"]}),
        "verses": concordance,
    }


def primary_recording(conn: Connection, verse_id: str) -> dict | None:
    """The recording where a verse is heard in the fullest context, for opening it as a mehfil."""
    row = conn.execute("""
        SELECT recording.id, recording.title, occurrence.id AS occurrence_id, occurrence.start_ms
        FROM occurrence JOIN recording ON recording.id = occurrence.recording_id
        WHERE occurrence.verse_id = ?
        ORDER BY (SELECT count(*) FROM occurrence other WHERE other.recording_id = recording.id) DESC,
                 recording.rowid, occurrence.seq LIMIT 1
    """, (verse_id,)).fetchone()
    return dict(row) if row else None


# Edits

def motif_slug(label: str) -> tuple[str, str]:
    label = label.strip().lstrip("#").strip()
    slug = re.sub(r"[\W_]+", "-", label.casefold()).strip("-")
    if not slug:
        raise ValueError("Motifs must contain a letter or number")
    return slug, label


def add_verse_motif(conn: Connection, verse_id: str, label: str) -> list[dict]:
    require_verse(conn, verse_id)
    slug, label = motif_slug(label)
    attach_motif(conn, verse_id, slug, label)
    return verse_motifs(conn, verse_id)


def remove_verse_motif(conn: Connection, verse_id: str, slug: str) -> None:
    require_verse(conn, verse_id)
    removed = conn.execute("""
        DELETE FROM verse_motif WHERE verse_id = ? AND motif_id = (SELECT id FROM motif WHERE slug = ?)
    """, (verse_id, slug)).rowcount
    if not removed:
        raise NotFound(f"Motif {slug} is not attached to verse {verse_id}")


def update_interpretation(conn: Connection, interpretation_id: str, changes: dict) -> dict:
    current = conn.execute("SELECT verse_id FROM interpretation WHERE id = ?", (interpretation_id,)).fetchone()
    if current is None:
        raise NotFound(f"Interpretation {interpretation_id} was not found")
    fields = {key: changes[key] for key in ("kind", "body", "author") if key in changes}
    if fields:
        assignments = ", ".join(f"{key} = :{key}" for key in fields)
        conn.execute(f"UPDATE interpretation SET {assignments} WHERE id = :id", fields | {"id": interpretation_id})
        record_event(conn, current["verse_id"], "annotate")
    return dict(conn.execute(
        "SELECT id, verse_id, kind, body, author, created_at FROM interpretation WHERE id = ?", (interpretation_id,)
    ).fetchone())


def delete_interpretation(conn: Connection, interpretation_id: str) -> None:
    if not conn.execute("DELETE FROM interpretation WHERE id = ?", (interpretation_id,)).rowcount:
        raise NotFound(f"Interpretation {interpretation_id} was not found")


WORK_EDITABLE = ("title", "form", "language", "radif", "qafiya_family", "behr", "story", "source_url")


def update_work(conn: Connection, work_id: str, changes: dict) -> dict:
    require_work(conn, work_id)
    fields = {key: changes[key] for key in WORK_EDITABLE if key in changes}
    for key in ("title", "form", "language"):
        if key in fields and not (fields[key] or "").strip():
            raise ValueError(f"The work {key} cannot be blank")
    if fields:
        assignments = ", ".join(f"{key} = :{key}" for key in fields)
        conn.execute(f"UPDATE work SET {assignments} WHERE id = :id", fields | {"id": work_id})
    return get_work(conn, work_id)


def compact_work_positions(conn: Connection, work_id: str) -> None:
    ordered = conn.execute(
        "SELECT verse_id FROM work_verse WHERE work_id = ? ORDER BY position", (work_id,)
    ).fetchall()
    if not ordered:
        return
    conn.execute("UPDATE work_verse SET position = position + 1000000 WHERE work_id = ?", (work_id,))
    for idx, row in enumerate(ordered, start=1):
        conn.execute("UPDATE work_verse SET position = ? WHERE work_id = ? AND verse_id = ?",
                     (idx, work_id, row["verse_id"]))


def seat_verse(conn: Connection, work_id: str, verse_id: str, position: int | None, role: str | None) -> None:
    """Place a verse in a work at exact 1-based position, keeping all positions densely numbered 1..N."""
    existing = conn.execute(
        "SELECT position, role, source_id FROM work_verse WHERE work_id = ? AND verse_id = ?", (work_id, verse_id)
    ).fetchone()
    role = role or (existing["role"] if existing else "body")
    source_id = existing["source_id"] if existing else None
    ordered = [
        row["verse_id"] for row in conn.execute(
            "SELECT verse_id FROM work_verse WHERE work_id = ? ORDER BY position", (work_id,)
        ).fetchall()
        if row["verse_id"] != verse_id
    ]
    if existing:
        conn.execute("DELETE FROM work_verse WHERE work_id = ? AND verse_id = ?", (work_id, verse_id))
    target_pos = position if position is not None else (existing["position"] if existing else len(ordered) + 1)
    insert_at = max(0, min(target_pos - 1, len(ordered)))
    ordered.insert(insert_at, verse_id)
    conn.execute("UPDATE work_verse SET position = position + 1000000 WHERE work_id = ?", (work_id,))
    for idx, vid in enumerate(ordered, start=1):
        if vid == verse_id:
            conn.execute(
                "INSERT INTO work_verse (work_id, verse_id, position, role, source_id) VALUES (?, ?, ?, ?, ?)",
                (work_id, verse_id, idx, role, source_id),
            )
        else:
            conn.execute("UPDATE work_verse SET position = ? WHERE work_id = ? AND verse_id = ?",
                         (idx, work_id, vid))


def update_verse(conn: Connection, verse_id: str, changes: dict) -> VerseDetail:
    require_verse(conn, verse_id)
    for key in ("language", "completeness"):
        if changes.get(key) is not None:
            conn.execute(f"UPDATE verse SET {key} = ? WHERE id = ?", (changes[key], verse_id))
    position, role = changes.get("position"), changes.get("role")
    old_works = [row["work_id"] for row in conn.execute("SELECT work_id FROM work_verse WHERE verse_id = ?", (verse_id,))]
    target = None
    if changes.get("work_id"):
        target = require_work(conn, changes["work_id"])["id"]
    elif changes.get("work_title") and changes["work_title"].strip():
        target = ensure_work(conn, changes["work_title"].strip(), None)
    elif "work_id" in changes and changes["work_id"] is None:
        conn.execute("DELETE FROM work_verse WHERE verse_id = ?", (verse_id,))
        for old_work in old_works:
            compact_work_positions(conn, old_work)
    elif position is not None or role is not None:
        target = verse_work(conn, verse_id).get("id")
        if target is None:
            raise ValueError("Attach the verse to a work before setting its position or role")
    if target:
        # Moving a verse takes it out of any other work and compacts those source works.
        conn.execute("DELETE FROM work_verse WHERE verse_id = ? AND work_id != ?", (verse_id, target))
        for old_work in old_works:
            if old_work != target:
                compact_work_positions(conn, old_work)
        seat_verse(conn, target, verse_id, position, role)
    return get_verse(conn, verse_id)
