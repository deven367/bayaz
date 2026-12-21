from collections.abc import Iterable, Iterator
import json
from sqlite3 import Connection

from .db import atomic
from .domain.repository import get_recording, get_verse, get_work, person_capsule, rows, timestamp_label
from .search.index import annotate_all, rebuild

HEADER = {"format": "bayaz", "version": 1}
TABLES = (
    "person", "source", "work", "verse", "work_verse", "reading", "reading_line",
    "claim", "claim_evidence", "interpretation", "lexeme", "lexeme_alias", "sense",
    "verse_lexeme", "motif", "verse_motif", "performance", "recording", "occurrence",
    "bookmark", "interaction_event", "daily_selection", "channel", "channel_video", "video_inspection",
)
# Columns added after version 1 exports began. A missing field takes the column default.
OPTIONAL_FIELDS = {
    "person": {"lifespan", "place", "tradition", "capsule"},
    "work": {"story", "source_url"},
    "verse": {"language"},
    "occurrence": {"bayaan", "bayaan_ms", "movement", "sung_lines", "callback_work_id"},
    "lexeme": {"headword_hi"},
    "channel": {"total_video_count", "last_synced_at"},
    "channel_video": {"inspected_at", "subtitle_languages", "segment_count"},
}


def iter_jsonl(conn: Connection) -> Iterator[str]:
    with atomic(conn, write=False):
        yield json.dumps(HEADER) + "\n"
        for table in TABLES:
            for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid"):
                yield json.dumps({"table": table, "row": dict(row)}, ensure_ascii=False) + "\n"


def export_jsonl(conn: Connection) -> str:
    return "".join(iter_jsonl(conn))


def import_jsonl(conn: Connection, content: str | Iterable[str]) -> dict[str, int]:
    """Restore a versioned export in one transaction, rejecting conflicting records."""
    lines = iter(content.splitlines() if isinstance(content, str) else content)
    if json.loads(next(lines, "null")) != HEADER:
        raise ValueError("Expected a Bayāz JSONL version 1 header")
    counts: dict[str, int] = {}
    with atomic(conn):
        # The preferred reading and its parent verse point at each other.
        conn.execute("PRAGMA defer_foreign_keys = ON")
        columns = {
            table: tuple(column["name"] for column in conn.execute(f"PRAGMA table_info({table})"))
            for table in TABLES
        }
        inserts: dict[tuple[str, tuple[str, ...]], str] = {}
        missing_language: list[str] = []
        for line_no, line in enumerate(lines, start=2):
            if not line.strip():
                continue
            entry = json.loads(line)
            if not isinstance(entry, dict) or not isinstance(entry.get("table"), str):
                raise ValueError(f"Invalid record on line {line_no}")
            table, record = entry["table"], entry.get("row")
            if table not in columns or not isinstance(record, dict):
                raise ValueError(f"Invalid table or fields on line {line_no}")
            expected = set(columns[table])
            if not expected.difference(OPTIONAL_FIELDS.get(table, ())) <= record.keys() <= expected:
                raise ValueError(f"Invalid table or fields on line {line_no}")
            fields = tuple(field for field in columns[table] if field in record)
            statement = inserts.get((table, fields))
            if statement is None:
                statement = inserts[table, fields] = (
                    f"INSERT INTO {table} ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})"
                )
            conn.execute(statement, tuple(record[field] for field in fields))
            if table == "verse" and "language" not in record:
                missing_language.append(record["id"])
            counts[table] = counts.get(table, 0) + 1
        if missing_language:
            placeholders = ", ".join("?" for _ in missing_language)
            conn.execute(f"""
                UPDATE verse SET language = 'hi'
                WHERE id IN ({placeholders})
                  AND language = 'ur'
                  AND EXISTS (SELECT 1 FROM reading JOIN reading_line ON reading_line.reading_id = reading.id
                              WHERE reading.verse_id = verse.id AND script = 'hi')
                  AND NOT EXISTS (SELECT 1 FROM reading JOIN reading_line ON reading_line.reading_id = reading.id
                                  WHERE reading.verse_id = verse.id AND script = 'ur')
            """, tuple(missing_language))
            annotate_all(conn)
        rebuild(conn)
    return counts


def markdown_link(label: str, url: str | None) -> str:
    if not url:
        return label
    label = label.replace("[", "\\[").replace("]", "\\]")
    url = url.replace(" ", "%20").replace("<", "%3C").replace(">", "%3E")
    return f"[{label}](<{url}>)"


def append_reading(output: list[str], reading: dict, scripts: tuple[str, ...]) -> None:
    names = {"hi": "Devanagari", "roman": "Roman", "ur": "Urdu", "fa": "Persian"}
    label = reading["kind"].capitalize()
    if reading["source_label"]:
        label += f" · {reading['source_label']}"
    for script in scripts:
        lines = [line["text"] for line in reading["lines"] if line["script"] == script]
        if lines:
            output.extend((f"**{names[script]} · {label}**", ""))
            output.extend(f"> {part}  " for text in lines for part in text.splitlines())
            output.append("")


def append_note(output: list[str], note: dict) -> None:
    labels = {"literal": "English meaning", "majazi": "Romantic love", "haqiqi": "Spiritual love"}
    label = labels.get(note["kind"], note["kind"].capitalize())
    author = f" · {note['author']}" if note["author"] else ""
    output.extend((f"**{label}{author}**", "", note["body"], ""))


def export_markdown(conn: Connection) -> str:
    output = ["# Bayāz (بیاض)", ""]
    with atomic(conn, write=False):
        for row in rows(conn, "SELECT id FROM verse ORDER BY created_at, rowid"):
            verse = get_verse(conn, row["id"])
            preferred = next((item for item in verse["readings"] if item["id"] == verse["preferred_reading_id"]), None)
            first_lines = {line["script"]: line["text"] for line in (preferred or {}).get("lines", [])
                           if line["line_no"] == 1}
            first_line = next((first_lines[script] for script in ("hi", "roman", "ur", "fa") if script in first_lines), None)
            heading = first_line or (verse["work"] or {}).get("title") or "Verse"
            output.extend((f"## {heading}", ""))
            for reading in verse["readings"]:
                append_reading(output, reading, ("hi", "roman"))
            for note in verse["interpretations"]:
                if note["kind"] == "literal":
                    append_note(output, note)
            for reading in verse["readings"]:
                append_reading(output, reading, ("ur", "fa"))
            for claim in verse["claims"]:
                scope = "selected lines, " if claim["relation"] == "excerpt" else ""
                output.append(f"- {claim['person_name']} ({scope}{claim['status']})")
                if claim["rationale"]:
                    output.append(f"  {claim['rationale']}")
                for evidence in claim["evidence"]:
                    link = markdown_link(evidence["source_title"], evidence["url"])
                    locator = f" · {evidence['locator']}" if evidence["locator"] else ""
                    output.append(f"  - {link} ({evidence['stance']}{locator})")
            if verse["claims"]:
                output.append("")
            for note in verse["interpretations"]:
                if note["kind"] != "literal":
                    append_note(output, note)
            if verse["motifs"]:
                output.extend((" ".join("#" + motif["slug"] for motif in verse["motifs"]), ""))
            for recording in verse["recordings"]:
                label = f"{recording['performer']} — {recording['title']}"
                cue = f" · {recording['timestamp_label']}" if recording["timestamp_label"] else ""
                if recording["sung_lines"]:
                    cue += f" · sang {recording['sung_lines']} line{'s' if recording['sung_lines'] > 1 else ''}"
                output.append(f"- {markdown_link(label, recording['url'])}{cue}")
            if verse["recordings"]:
                output.append("")
        append_works(output, conn)
        append_poets(output, conn)
        append_mehfils(output, conn)
    return "\n".join(output).rstrip() + "\n"


def append_works(output: list[str], conn: Connection) -> None:
    works = [get_work(conn, row["id"]) for row in rows(conn, """
        SELECT id FROM work WHERE story IS NOT NULL OR source_url IS NOT NULL ORDER BY title COLLATE NOCASE, id
    """)]
    if not works:
        return
    output.extend(("# Poems", ""))
    for work in works:
        poet = f" · {work['poet']['name']}" if work["poet"] else ""
        output.extend((f"## {work['title']}{poet}", ""))
        details = " · ".join(str(work[key]) for key in ("form", "language", "behr") if work[key])
        if details:
            output.extend((f"*{details}*", ""))
        if work["story"]:
            output.extend((work["story"], ""))
        if work["source_url"]:
            output.extend((f"Source: {markdown_link(work['source_url'], work['source_url'])}", ""))


def append_poets(output: list[str], conn: Connection) -> None:
    people = [person_capsule(conn, row["id"]) for row in rows(conn, """
        SELECT id FROM person WHERE coalesce(lifespan, place, tradition, capsule) IS NOT NULL ORDER BY name
    """)]
    if not people:
        return
    output.extend(("# Poets", ""))
    for person in people:
        facts = " · ".join(person[key] for key in ("lifespan", "place", "tradition") if person[key])
        output.extend((f"## {person['name']}", ""))
        if facts:
            output.extend((f"*{facts}*", ""))
        if person["capsule"]:
            output.extend((person["capsule"], ""))


def append_mehfils(output: list[str], conn: Connection) -> None:
    recordings = [get_recording(conn, row["id"]) for row in rows(conn, """
        SELECT DISTINCT recording.id FROM recording JOIN occurrence ON occurrence.recording_id = recording.id
        WHERE occurrence.movement IS NOT NULL OR occurrence.bayaan IS NOT NULL ORDER BY recording.rowid
    """)]
    if not recordings:
        return
    output.extend(("# Mehfils", ""))
    for recording in recordings:
        output.extend((f"## {markdown_link(recording['title'], recording['url'])}", ""))
        facts = " · ".join(str(recording[key]) for key in ("performer", "venue", "date") if recording[key])
        output.extend((f"*{facts}*", ""))
        movement = None
        for occurrence in recording["occurrences"]:
            if occurrence["movement"] and occurrence["movement"] != movement:
                movement = occurrence["movement"]
                output.extend((f"### {movement}", ""))
            verse = occurrence["verse"]
            sung = next((reading for reading in verse["readings"] if reading["id"] == occurrence["reading_id"]),
                        verse["readings"][0] if verse["readings"] else None)
            first = next((line["text"] for script in ("hi", "roman", "ur")
                          for line in (sung or {}).get("lines", []) if line["script"] == script), "")
            poet = f" — {verse['poet']['name']}" if verse["poet"] else ""
            extra = f" · sang {occurrence['sung_lines']} line" if occurrence["sung_lines"] == 1 else ""
            output.append(f"- {occurrence['timestamp_label'] or ''} · {occurrence['role']}{extra} · {first}{poet}")
            if occurrence["note"]:
                output.append(f"  {occurrence['note']}")
            if occurrence["bayaan"]:
                cue = timestamp_label(occurrence["bayaan_ms"])
                output.append(f"  > Bayaan{f' ({cue})' if cue else ''}: {occurrence['bayaan']}")
        output.append("")
