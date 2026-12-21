import re
from sqlite3 import Connection
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from . import youtube
from .db import atomic
from .domain import repository as repo
from .search.index import annotate_reading, index_reading
from .search.normalize import normalize

ReadingKind = Literal["published", "performed", "remembered", "editorial"]
AttributionStatus = Literal["suggested", "supported", "accepted", "disputed", "rejected", "traditional"]
InterpretationKind = Literal["literal", "majazi", "haqiqi", "personal", "commentary"]
OccurrenceRole = Literal["base", "girah", "repetition", "improv"]
Stance = Literal["supporting", "contradicting"]


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Text must contain a non-whitespace character")
    return value


def web_url(value: str) -> str:
    value = value.strip()
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Enter an HTTP or HTTPS URL")
    return value


def language_code(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", value):
        raise ValueError("Use a language code such as ur, hi, pa, fa or awa")
    return value


Text = Annotated[str, AfterValidator(nonblank)]
WebURL = Annotated[str, AfterValidator(web_url)]
Language = Annotated[str, AfterValidator(language_code)]
Completeness = Literal["complete", "partial"]


class ReadingLines(BaseModel):
    roman_lines: list[str] | None = None
    urdu_lines: list[str] | None = None
    hindi_lines: list[str] | None = None

    @field_validator("roman_lines", "urdu_lines", "hindi_lines")
    @classmethod
    def discard_blank_lines(cls, lines: list[str] | None) -> list[str] | None:
        return [line for line in lines if line.strip()] if lines is not None else None

    @model_validator(mode="after")
    def require_lines(self):
        if not (self.roman_lines or self.urdu_lines or self.hindi_lines):
            raise ValueError("Enter at least one Roman, Urdu, or Hindi line")
        return self


class ReadingInput(ReadingLines):
    kind: ReadingKind = "remembered"
    source_label: str | None = None
    make_preferred: bool = False


class ClaimInput(BaseModel):
    person_name: Text
    status: AttributionStatus
    rationale: str | None = None
    source_title: str | None = None
    source_url: WebURL | None = None
    stance: Stance = "supporting"


class InterpretationInput(BaseModel):
    kind: InterpretationKind
    body: Text
    author: str | None = None


class RecordingInput(BaseModel):
    performer: Text
    title: str | None = None
    url: WebURL
    timestamp: str | int | None = None
    role: OccurrenceRole = "base"
    note: str | None = None


class CaptureInput(ReadingLines):
    poet_name: str | None = None
    attribution_status: AttributionStatus = "suggested"
    source_title: str | None = None
    source_url: WebURL | None = None
    work_title: str | None = None
    radif: str | None = None
    reading_kind: ReadingKind = "remembered"
    literal: str | None = None
    majazi: str | None = None
    haqiqi: str | None = None
    personal_note: str | None = None
    motifs: list[Text] | None = None
    recording_performer: str | None = None
    recording_title: str | None = None
    recording_url: WebURL | None = None
    timestamp: str | int | None = None
    occurrence_role: OccurrenceRole = "base"
    language: Language | None = None

    @model_validator(mode="after")
    def validate_recording(self):
        if youtube.extract_video_id(self.recording_url) and not (self.recording_performer or "").strip():
            self.recording_performer = repo.UNKNOWN_PERFORMER
        if bool(self.recording_performer and self.recording_performer.strip()) != bool(self.recording_url):
            raise ValueError("A recording requires both a performer and a URL")
        if self.timestamp is not None and self.recording_url is None:
            raise ValueError("A timestamp requires a recording URL")
        return self


class VersePatch(BaseModel):
    language: Language | None = None
    completeness: Completeness | None = None
    work_id: str | None = None
    work_title: str | None = None
    position: Annotated[int, Field(gt=0)] | None = None
    role: Annotated[str, AfterValidator(nonblank)] | None = None


class WorkPatch(BaseModel):
    title: Text | None = None
    form: Text | None = None
    language: Language | None = None
    radif: str | None = None
    qafiya_family: str | None = None
    behr: str | None = None
    story: str | None = None
    source_url: WebURL | None = None

    @model_validator(mode="after")
    def keep_required_columns(self):
        for key in ("title", "form", "language"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"The work {key} cannot be cleared")
        for key in ("radif", "qafiya_family", "behr", "story"):
            if key in self.model_fields_set:
                val = getattr(self, key)
                if isinstance(val, str) and not val.strip():
                    setattr(self, key, None)
        return self


class InterpretationPatch(BaseModel):
    kind: InterpretationKind | None = None
    body: Text | None = None
    author: str | None = None

    @model_validator(mode="after")
    def keep_required_columns(self):
        for key in ("kind", "body"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"The interpretation {key} cannot be cleared")
        return self


class MotifInput(BaseModel):
    label: Text


class CompletionInput(ReadingLines):
    """A sourced full text for a verse that was only partly sung."""
    kind: ReadingKind = "published"
    source_title: str | None = None
    source_url: WebURL | None = None
    make_preferred: bool = True


def complete_verse(conn: Connection, verse_id: str, payload: CompletionInput) -> repo.VerseDetail:
    verse = repo.require_verse(conn, verse_id)
    previous = verse["preferred_reading_id"]
    prior_min = conn.execute("""
        SELECT min(max_line) FROM (
            SELECT max(line_no) AS max_line FROM reading_line rl
            JOIN reading r ON r.id = rl.reading_id WHERE r.verse_id = ? GROUP BY r.id
        )
    """, (verse_id,)).fetchone()[0]
    source_id = repo.ensure_source(conn, payload.source_title, payload.source_url)
    # Never overwrite a reading linked to a recording occurrence (the sung text); only update an existing unlinked completion.
    reading_count = conn.execute("SELECT count(*) FROM reading WHERE verse_id = ?", (verse_id,)).fetchone()[0]
    existing = conn.execute("""
        SELECT id FROM reading
        WHERE verse_id = ? AND kind = ? AND coalesce(source_id, '') = coalesce(?, '')
          AND (? > 1 OR id != coalesce(?, ''))
          AND NOT EXISTS (SELECT 1 FROM occurrence o WHERE o.reading_id = reading.id)
        ORDER BY revision DESC LIMIT 1
    """, (verse_id, payload.kind, source_id, reading_count, previous)).fetchone()
    if existing:
        reading_id = existing["id"]
        conn.execute("DELETE FROM reading_line WHERE reading_id = ?", (reading_id,))
        scripts = {"roman": payload.roman_lines, "ur": payload.urdu_lines, "hi": payload.hindi_lines}
        for script, lines in scripts.items():
            for line_no, text in enumerate(lines or [], start=1):
                conn.execute("INSERT INTO reading_line (reading_id, line_no, script, text) VALUES (?, ?, ?, ?)",
                             (reading_id, line_no, script, text))
        conn.execute("UPDATE reading SET revision = revision + 1 WHERE id = ?", (reading_id,))
        if payload.make_preferred:
            conn.execute("UPDATE verse SET preferred_reading_id = ? WHERE id = ?", (reading_id, verse_id))
        annotate_reading(conn, reading_id)
        index_reading(conn, reading_id)
        reading = repo.get_reading(conn, reading_id)
    else:
        reading = add_reading(conn, verse_id, ReadingInput(
            kind=payload.kind, roman_lines=payload.roman_lines, urdu_lines=payload.urdu_lines,
            hindi_lines=payload.hindi_lines, make_preferred=payload.make_preferred,
        ), source_id)
    count = max(line["line_no"] for line in reading["lines"])
    is_partial = verse["completeness"] == "partial" or (prior_min is not None and count > prior_min)
    conn.execute("""
        UPDATE verse SET completeness = ?,
            kind = CASE WHEN kind IN ('misra', 'fragment') AND ? > 1 THEN CASE WHEN ? = 2 THEN 'sher' ELSE 'stanza' END
                        ELSE kind END
        WHERE id = ?
    """, ("partial" if is_partial else verse["completeness"], count, count, verse_id))
    # Earlier occurrences keep pointing at what was sung, and say how much of the full text that was.
    conn.execute("UPDATE occurrence SET reading_id = ? WHERE verse_id = ? AND reading_id IS NULL", (previous, verse_id))
    conn.execute("""
        UPDATE occurrence
        SET sung_lines = (SELECT max(line_no) FROM reading_line WHERE reading_id = occurrence.reading_id)
        WHERE verse_id = :verse AND sung_lines IS NULL AND reading_id IS NOT NULL AND reading_id != :reading
          AND (SELECT max(line_no) FROM reading_line WHERE reading_id = occurrence.reading_id) < :count
    """, {"verse": verse_id, "reading": reading["id"], "count": count})
    return repo.get_verse(conn, verse_id)


class YouTubeAdd(ReadingLines):
    url: WebURL
    title: Text
    performer: str | None = None
    poet: str | None = None
    literal: str | None = None
    starts_ms: list[Annotated[int, Field(ge=0, le=2**63 - 1)]] = Field(min_length=1)


def add_youtube(conn: Connection, selection: YouTubeAdd) -> dict:
    """Reuse a reading only within this upload. A retry must not duplicate its occurrences."""
    url = youtube.video_location(selection.url)
    performer = (selection.performer or "").strip() or repo.UNKNOWN_PERFORMER
    scripts = {"hi": selection.hindi_lines, "ur": selection.urdu_lines, "roman": selection.roman_lines}
    wanted = sorted((script, n, normalize(text)) for script, lines in scripts.items()
                    for n, text in enumerate(lines or [], 1))
    with atomic(conn):
        recording_id = repo.recording_for_url(conn, url, performer)
        verse_id = reading_id = None
        for row in conn.execute("""
            SELECT DISTINCT verse_id, reading_id FROM occurrence
            WHERE recording_id = ? AND reading_id IS NOT NULL
        """, (recording_id,)):
            lines = repo.get_reading(conn, row["reading_id"])["lines"]
            if sorted((line["script"], line["line_no"], normalize(line["text"])) for line in lines) == wanted:
                verse_id, reading_id = row["verse_id"], row["reading_id"]
                break
        created = verse_id is None
        if created:
            verse = insert_capture(conn, CaptureInput(
                hindi_lines=selection.hindi_lines, urdu_lines=selection.urdu_lines, roman_lines=selection.roman_lines,
                reading_kind="performed", source_title=selection.title, source_url=url,
                poet_name=selection.poet, literal=selection.literal,
            ), repo.new_id())
            verse_id, reading_id = verse["id"], verse["preferred_reading_id"]
        existing = {row[0] for row in conn.execute(
            "SELECT start_ms FROM occurrence WHERE recording_id = ? AND reading_id = ?", (recording_id, reading_id),
        )}
        for start in sorted(set(selection.starts_ms) - existing):
            repo.add_occurrence(
                conn, verse_id, performer, selection.title, url, "youtube", youtube.extract_video_id(url),
                start, "repetition" if existing else "base", None, reading_id,
            )
            existing.add(start)
        return {"id": verse_id, "created": created}


def parse_timestamp(value: str | int | None) -> int | None:
    """Return milliseconds from a time, seconds, or a URL with a timestamp."""
    if value is None:
        return None
    seconds_only = isinstance(value, int)
    value = str(value).strip().lower()
    if not value:
        return None
    if "://" in value or "=" in value:
        url = urlsplit(value)
        query = parse_qs(url.query or (value.lstrip("?&#") if "://" not in value else ""))
        fragment = parse_qs(url.fragment)
        timestamp = next((params[key][0] for params in (query, fragment)
                          for key in ("t", "start", "time_continue") if key in params), None)
        if timestamp is None:
            if "://" in value:
                return None
            raise ValueError("Use t= or start= for a share timestamp")
        value = timestamp
        seconds_only = True

    milliseconds = 0
    if re.fullmatch(r"[0-9]+(?::[0-9]{1,2}){1,2}(?:\.[0-9]{1,3})?", value):
        value, _, fraction = value.partition(".")
        milliseconds = int(fraction.ljust(3, "0"))
        parts = [int(part) for part in value.split(":")]
        if any(part >= 60 for part in parts[1:]):
            raise ValueError("Timestamp minutes and seconds after a colon must be below 60")
        seconds = sum(part * 60 ** power for power, part in enumerate(reversed(parts)))
    elif re.fullmatch(r"[0-9]+", value):
        seconds = int(value)
        if not seconds_only and len(value) == 4 and int(value[2:]) < 60:
            seconds = int(value[:2]) * 60 + int(value[2:])
    elif match := re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", value):
        hours, minutes, remainder = (int(group or 0) for group in match.groups())
        seconds = hours * 3600 + minutes * 60 + remainder
    else:
        raise ValueError("Enter a timestamp such as 14:20, 14m20s, or t=860")
    if seconds * 1000 + milliseconds > (2**63 - 1):
        raise ValueError("Timestamp is too large")
    return seconds * 1000 + milliseconds


def recording_location(url: str) -> tuple[str, str, str | None]:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    host = host.removeprefix("www.").removeprefix("m.")
    parts = parsed.path.strip("/").split("/")
    video = None
    if host == "youtu.be":
        video = parts[0]
    elif host in {"youtube.com", "youtube-nocookie.com", "music.youtube.com"}:
        if parts[0] == "watch":
            video = parse_qs(parsed.query).get("v", [None])[0]
        elif len(parts) > 1 and parts[0] in {"embed", "shorts", "live", "v"}:
            video = parts[1]
    if video and re.fullmatch(r"[A-Za-z0-9_-]+", video):
        return f"https://www.youtube.com/watch?v={video}", "youtube", video
    return url, "web", None


def add_recording(
    conn: Connection, verse_id: str, payload: RecordingInput, reading_id: str | None = None, *, detail: bool = True,
) -> dict | None:
    start_ms = parse_timestamp(payload.timestamp)
    if start_ms is None:
        start_ms = parse_timestamp(payload.url)
    url, provider, external_id = recording_location(payload.url)
    return repo.add_occurrence(
        conn, verse_id, payload.performer.strip(), payload.title, url, provider, external_id,
        start_ms, payload.role, payload.note, reading_id, detail=detail,
    )


def add_reading(conn: Connection, verse_id: str, payload: ReadingInput, source_id: str | None = None) -> dict:
    if source_id is None:
        source_id = repo.ensure_source(conn, payload.source_label, None)
    reading = repo.add_reading(
        conn, verse_id, payload.kind, source_id, payload.roman_lines or [], payload.urdu_lines or [],
        payload.make_preferred, hindi_lines=payload.hindi_lines or [],
    )
    annotate_reading(conn, reading["id"])
    index_reading(conn, reading["id"])
    return reading


def add_claim(conn: Connection, verse_id: str, payload: ClaimInput) -> dict:
    return repo.add_claim(
        conn, verse_id, payload.person_name.strip(), payload.status, payload.rationale,
        repo.ensure_source(conn, payload.source_title, payload.source_url), payload.stance,
    )


def capture(conn: Connection, payload: CaptureInput) -> repo.VerseDetail:
    with atomic(conn):
        return insert_capture(conn, payload, repo.new_id())


def insert_capture(
    conn: Connection, payload: CaptureInput, verse_id: str, *, position: int | None = None,
    role: str = "body", work_id: str | None = None, claim_rationale: str | None = None,
    claim_locator: str | None = None, detail: bool = True,
) -> repo.VerseDetail | None:
    count = max(len(lines or []) for lines in (payload.roman_lines, payload.urdu_lines, payload.hindi_lines))
    kind = "misra" if count == 1 else "sher" if count == 2 else "stanza"
    language = payload.language or ("ur" if payload.urdu_lines else "hi" if payload.hindi_lines else "ur")
    conn.execute(
        "INSERT INTO verse (id, kind, completeness) VALUES (?, ?, ?)",
        (verse_id, kind, "partial" if kind == "misra" else "complete"),
    )
    if language != "ur":  # 'ur' is the column default.
        conn.execute("UPDATE verse SET language = ? WHERE id = ?", (language, verse_id))
    source_id = repo.ensure_source(conn, payload.source_title, payload.source_url)
    if payload.work_title and payload.work_title.strip():
        work_id = work_id or repo.ensure_work(conn, payload.work_title.strip(), payload.radif)
        repo.place_verse(conn, work_id, verse_id, position, role, source_id)
    add_reading(conn, verse_id, ReadingInput(
        kind=payload.reading_kind, roman_lines=payload.roman_lines, urdu_lines=payload.urdu_lines,
        hindi_lines=payload.hindi_lines,
    ), source_id)
    if payload.poet_name and payload.poet_name.strip():
        repo.add_claim(
            conn, verse_id, payload.poet_name.strip(), payload.attribution_status,
            claim_rationale, source_id, locator=claim_locator,
        )
    for kind, body in (
        ("literal", payload.literal), ("majazi", payload.majazi), ("haqiqi", payload.haqiqi),
        ("personal", payload.personal_note),
    ):
        if body and body.strip():
            repo.add_interpretation(conn, verse_id, kind, body, None)
    for label in payload.motifs or []:
        repo.attach_motif(conn, verse_id, *repo.motif_slug(label))
    if payload.recording_url:
        add_recording(conn, verse_id, RecordingInput(
            performer=payload.recording_performer or "", title=payload.recording_title, url=payload.recording_url,
            role=payload.occurrence_role, timestamp=payload.timestamp,
        ))
    return repo.get_verse(conn, verse_id) if detail else None
