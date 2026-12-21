from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from math import exp
from sqlite3 import Connection

from .db import atomic
from .domain.repository import get_verse, primary_recording, rows

COOLDOWN_DAYS = 7


def day_lottery(day: date, salt: str = "") -> float:
    digest = sha256(f"{day.isoformat()}:{salt}".encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def local_day(timestamp: str) -> date:
    moment = datetime.fromisoformat(timestamp)
    return moment.astimezone().date() if moment.tzinfo else moment.date()


def choose(conn: Connection, day: date, seen_today: list[str]) -> tuple[str, str, str] | None:
    end = datetime.combine(day + timedelta(days=1), time.min).astimezone(timezone.utc)
    candidates = rows(conn, """
        WITH recent_activity AS (
            SELECT verse_id, count(*) FILTER (WHERE kind = 'dil') AS dil_count,
                   max(occurred_at) FILTER (WHERE kind IN ('visit', 'listen', 'annotate')) AS last_visit
            FROM interaction_event WHERE occurred_at < ? GROUP BY verse_id
        )
        SELECT verse.id, verse.created_at, authorship.person_id, last_visit,
            coalesce(dil_count, 0) AS dil_count, max(daily_selection.date) AS last_display
        FROM verse LEFT JOIN recent_activity ON recent_activity.verse_id = verse.id
        LEFT JOIN authorship ON authorship.verse_id = verse.id AND priority = 1
        LEFT JOIN daily_selection ON daily_selection.verse_id = verse.id AND daily_selection.date < ?
        GROUP BY verse.id
    """, (end.strftime("%Y-%m-%dT%H:%M:%SZ"), day.isoformat()))
    if not candidates:
        return None

    unseen = [verse for verse in candidates if verse["id"] not in seen_today]
    if seen_today and not unseen:
        last_seen = {verse_id: offset for offset, verse_id in enumerate(seen_today)}
        candidates.sort(key=lambda verse: last_seen[verse["id"]])
        return candidates[0]["id"], "Another verse from today's collection.", "cycle"

    candidates = unseen
    yesterday = (day - timedelta(days=1)).isoformat()
    previous = conn.execute("""
        SELECT daily_selection.verse_id, person_id FROM daily_selection
        LEFT JOIN authorship ON authorship.verse_id = daily_selection.verse_id AND priority = 1
        WHERE date = ? ORDER BY ordinal DESC LIMIT 1
    """, (yesterday,)).fetchone()
    if previous:
        candidates = [verse for verse in candidates if verse["id"] != previous["verse_id"]] or candidates
    cooldown = (day - timedelta(days=COOLDOWN_DAYS)).isoformat()
    candidates = [verse for verse in candidates if (verse["last_display"] or "") < cooldown] or candidates

    def neglected(verse: dict) -> tuple:
        return (
            local_day(verse["last_visit"] or verse["created_at"]),
            verse["last_display"] or "",
            verse["dil_count"],
            day_lottery(day, verse["id"]),
        )

    candidates.sort(key=neglected)
    if day.weekday() == 0 and not seen_today:
        return candidates[0]["id"], "A verse you've been away from the longest.", "forgotten"

    if previous and previous["person_id"]:
        candidates = [verse for verse in candidates if verse["person_id"] != previous["person_id"]] or candidates

    draw = day_lottery(day)
    if draw < 0.50:
        pool, reason = "familiar", "A verse from your collection worth hearing again."
    elif draw < 0.75:
        pool, reason = "forgotten", "A verse that has been quiet in your collection."
        candidates = candidates[:(len(candidates) + 4) // 5]
    elif draw < 0.90:
        pool, reason = "discovery", "A different corner of your collection."
        candidates = [verse for verse in candidates if not verse["dil_count"]] or candidates
    else:
        recent = [verse for verse in candidates
                  if local_day(verse["created_at"]) >= day - timedelta(days=14)]
        if recent:
            candidates = recent
            pool, reason = "recent", "A verse you collected recently."
        else:
            pool, reason = "familiar", "A verse from your collection worth hearing again."

    def weight(verse: dict) -> float:
        days = max(0, (day - local_day(verse["last_visit"] or verse["created_at"])).days)
        time_away = 1 - exp(-days / 45)
        dil = min(verse["dil_count"], 5) / 5
        variation = day_lottery(day, verse["id"])
        return 0.35 * time_away + 0.25 * dil + 0.05 * variation

    if candidates[0]["last_display"] and all(verse["last_display"] for verse in candidates):
        # If every eligible verse has already appeared recently, rotate through the oldest displays.
        first_display = min(verse["last_display"] for verse in candidates)
        candidates = [verse for verse in candidates if verse["last_display"] == first_display]
    pick = max(candidates, key=weight)
    return pick["id"], reason, pool


def context(verse: dict | None, recording: dict | None = None) -> dict:
    """Where Today's verse can open as a whole poem or as the mehfil it was sung in."""
    work = (verse or {}).get("work") or {}
    return {
        "work_id": work.get("id"), "work_title": work.get("title"),
        "recording_id": recording["id"] if recording else None,
        "recording_title": recording["title"] if recording else None,
        "occurrence_id": recording["occurrence_id"] if recording else None,
        "start_ms": recording["start_ms"] if recording else None,
    }


def daily_selection(conn: Connection, day: date | None = None, *, advance: bool = False) -> dict:
    day = day or date.today()
    key = day.isoformat()
    with atomic(conn):
        selections = rows(conn, """
            SELECT ordinal, verse_id, reason, pool FROM daily_selection WHERE date = ? ORDER BY ordinal
        """, (key,))
        if selections and not advance:
            chosen = selections[-1]
        else:
            if selections:
                conn.execute("""
                    UPDATE daily_selection SET dismissed_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                    WHERE date = ? AND ordinal = ?
                """, (key, selections[-1]["ordinal"]))
            selection = choose(conn, day, [item["verse_id"] for item in selections])
            if selection is None:
                empty = {"date": key, "verse": None, "reason": "Capture a verse to begin.", "pool": "empty"}
                return empty | context(None)
            chosen = dict(zip(("verse_id", "reason", "pool"), selection, strict=True))
            ordinal = selections[-1]["ordinal"] + 1 if selections else 0
            conn.execute("""
                INSERT INTO daily_selection (date, ordinal, verse_id, reason, pool) VALUES (?, ?, ?, ?, ?)
            """, (key, ordinal, *selection))
        verse = get_verse(conn, chosen["verse_id"])
        return {"date": key, "verse": verse, "reason": chosen["reason"], "pool": chosen["pool"]} | context(
            verse, primary_recording(conn, verse["id"])
        )
