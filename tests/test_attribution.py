import pytest

from bayaz.capture import CaptureInput, RecordingInput, add_recording, capture, parse_timestamp
from bayaz.db import atomic
from bayaz.domain import repository as repo
from bayaz.seed import FANA, REKHTA_GHAZAL, load_seed, seed_verse_id


def test_seed_preserves_accepted_disputed_and_performed_readings(seeded):
    verse = repo.get_verse(seeded, seed_verse_id(1))
    assert verse["role"] == "matla"
    assert verse["work"]["qafiya_family"] == "-am"
    accepted, disputed = verse["claims"]
    assert (accepted["person_name"], accepted["status"]) == (FANA, "accepted")
    assert accepted["evidence"][0]["url"] == REKHTA_GHAZAL
    assert (disputed["person_name"], disputed["status"]) == ("Fana Bulandshahri", "disputed")
    assert {evidence["stance"] for evidence in disputed["evidence"]} == {"supporting", "contradicting"}
    assert [(item["kind"], item["id"] == verse["preferred_reading_id"]) for item in verse["readings"]] == [
        ("published", True), ("performed", False),
    ]
    assert repo.get_summary(seeded, verse["id"])["poet_name"] == FANA
    assert repo.get_verse(seeded, seed_verse_id(8))["claims"][0]["status"] == "traditional"
    assert load_seed(seeded) == 0
    # The starter collection (15 verses, 1 work, 6 poets, 8 motifs, 15 lexemes, 5 recordings) plus the
    # Ybayv7RvCXg mehfil: 22 verses, 2 works, 4 new poets, 7 new motifs, 9 lexemes and 1 recording.
    assert repo.stats(seeded) == {
        "verses": 37, "works": 3, "poets": 10, "motifs": 15, "lexemes": 24, "recordings": 6,
    }


@pytest.mark.parametrize("value", [
    "14:20", "14m20s", "860", 860, "t=860", "1420", "https://youtu.be/example?t=14m20s",
    "https://www.youtube.com/watch?v=example&t=860", "https://www.youtube.com/embed/example?start=860",
])
def test_timestamp_formats(value):
    assert parse_timestamp(value) == 860_000


def test_multiple_recordings_and_repeated_occurrences(seeded):
    verse_id = seed_verse_id(1)
    with atomic(seeded):
        first = add_recording(seeded, verse_id, RecordingInput(
            performer="Example", url="https://youtu.be/reel?t=860", role="girah",
        ))
        second = add_recording(seeded, verse_id, RecordingInput(
            performer="Example", url="https://www.youtube.com/watch?v=reel", timestamp="15m",
            role="repetition",
        ))
    detail = repo.get_verse(seeded, verse_id)
    assert len(detail["recordings"]) == 5
    assert repo.get_summary(seeded, verse_id)["recording_count"] == 4
    assert first["recording_id"] == second["recording_id"]
    assert first["occurrence_id"] != second["occurrence_id"]
    assert (first["start_ms"], first["timestamp_label"], first["role"]) == (860_000, "14:20", "girah")
    assert (second["start_ms"], second["timestamp_label"]) == (900_000, "15:00")


def test_failed_capture_rolls_back_verse_claim_and_search(conn):
    with pytest.raises(ValueError, match="Timestamp"):
        capture(conn, CaptureInput(
            roman_lines=["Verses to roll back"], poet_name="Rollback Poet", motifs=["dard"],
            recording_performer="Example", recording_url="https://youtu.be/reel", timestamp="1:99",
        ))
    assert repo.stats(conn)["verses"] == 0
    assert conn.execute("SELECT count(*) FROM person").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM search_token").fetchone()[0] == 0
