from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from bayaz.capture import CaptureInput, capture
from bayaz.db import database
from bayaz.domain.repository import activity, record_event
from bayaz.resurface import daily_selection

MONDAY = date(2026, 12, 7)


def test_stable_selection_rotates_through_seven_day_cooldown(seeded):
    pick = daily_selection(seeded, MONDAY)
    identifier = pick["verse"]["id"]
    record_event(seeded, identifier, "dil")
    still_today = daily_selection(seeded, MONDAY)
    assert still_today["verse"]["id"] == identifier
    assert still_today["reason"] == pick["reason"]
    assert still_today["pool"] == pick["pool"]
    ids = [daily_selection(seeded, MONDAY + timedelta(days=i))["verse"]["id"] for i in range(8)]
    assert len(set(ids)) == 8
    assert activity(seeded, identifier)["last_visited_at"] is None


def test_weekly_fairness_surfaces_neglected_verse(conn):
    neglected = capture(conn, CaptureInput(roman_lines=["Neglected"]))
    favorite = capture(conn, CaptureInput(roman_lines=["Recently seen"]))
    record_event(conn, neglected["id"], "visit", "2026-05-01T12:00:00Z")
    record_event(conn, favorite["id"], "visit", "2026-12-06T12:00:00Z")
    for _ in range(5):
        record_event(conn, favorite["id"], "dil", "2026-12-06T12:00:00Z")
    pick = daily_selection(conn, MONDAY)
    assert pick["verse"]["id"] == neglected["id"]
    assert pick["pool"] == "forgotten"


def test_next_soft_dismisses_and_cycles(conn):
    for line in ("One", "Two"):
        capture(conn, CaptureInput(roman_lines=[line]))
    first = daily_selection(conn, MONDAY)
    second = daily_selection(conn, MONDAY, advance=True)
    assert first["verse"]["id"] != second["verse"]["id"]
    assert daily_selection(conn, MONDAY) == second
    assert daily_selection(conn, MONDAY, advance=True)["verse"]["id"] == first["verse"]["id"]
    rows = conn.execute("SELECT dismissed_at FROM daily_selection ORDER BY ordinal").fetchall()
    assert [bool(row["dismissed_at"]) for row in rows] == [True, True, False]


def test_concurrent_first_request_creates_one_selection(tmp_path):
    path = tmp_path / "concurrent.db"
    with database(path) as conn:
        capture(conn, CaptureInput(roman_lines=["One"]))
        capture(conn, CaptureInput(roman_lines=["Two"]))

    def read():
        with database(path) as conn:
            return daily_selection(conn, MONDAY)

    with ThreadPoolExecutor(max_workers=4) as executor:
        picks = list(executor.map(lambda _: read(), range(8)))
    assert all(pick == picks[0] for pick in picks)
    with database(path) as conn:
        assert conn.execute("SELECT count(*) FROM daily_selection").fetchone()[0] == 1


def test_concurrent_database_initialization_enables_wal_and_migrates_once(tmp_path):
    from threading import Barrier

    path = tmp_path / "first-open.db"
    ready = Barrier(8, timeout=10)

    def initialize():
        ready.wait()
        with database(path) as conn:
            return (
                conn.execute("PRAGMA user_version").fetchone()[0],
                conn.execute("PRAGMA journal_mode").fetchone()[0],
                conn.execute("PRAGMA foreign_keys").fetchone()[0],
            )

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(initialize) for _ in range(8)]
        assert [future.result() for future in futures] == [(4, "wal", 1)] * 8
