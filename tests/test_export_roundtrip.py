from datetime import date
import io
import json
from sqlite3 import IntegrityError

import pytest

from bayaz.db import atomic, database
from bayaz.domain.repository import get_verse, record_event
from bayaz.export import export_jsonl, export_markdown, import_jsonl
from bayaz.resurface import daily_selection
from bayaz.search.rank import search
from bayaz.seed import MEHFIL_URL, mehfil_id, seed_verse_id
from conftest import SEED_VERSES


def test_lossless_jsonl_roundtrip_rebuilds_search(seeded, tmp_path):
    verse_id = seed_verse_id(1)
    with atomic(seeded):
        seeded.execute("""
            UPDATE verse_lexeme SET sense_id = (
                SELECT sense.id FROM sense WHERE sense.lexeme_id = verse_lexeme.lexeme_id
            ) WHERE verse_id = ?
        """, (verse_id,))
        seeded.execute("""
            INSERT INTO bookmark (id, occurrence_id, anchor_ms, clip_start_ms, clip_end_ms, note, dil)
            SELECT 'bookmark-test', id, 860000, 830000, 875000, 'First phrase', 1
            FROM occurrence WHERE verse_id = ? LIMIT 1
        """, (verse_id,))
        record_event(seeded, verse_id, "dil")
        record_event(seeded, verse_id, "visit")
    da = date(2026, 12, 7)
    daily_selection(seeded, da)
    expected_daily = daily_selection(seeded, da, advance=True)
    portable = export_jsonl(seeded)
    assert "اہلِ دیر و حرم رہ گئے" in portable
    assert '"format": "bayaz", "version": 1' in portable.splitlines()[0]
    assert '"table": "search_token"' not in portable

    with database(tmp_path / "restored.db") as restored:
        counts = import_jsonl(restored, io.StringIO(portable))
        assert counts["verse"] == SEED_VERSES
        assert counts["recording"] == 6
        assert counts["bookmark"] == 1
        assert counts["claim_evidence"] == 38
        assert export_jsonl(restored) == portable
        assert get_verse(restored, verse_id) == get_verse(seeded, verse_id)
        assert daily_selection(restored, da) == expected_daily
        assert search(restored, "der haram") == search(seeded, "der haram")
        assert restored.execute("PRAGMA foreign_key_check").fetchall() == []


def test_invalid_import_rolls_back(seeded):
    # Use a separate empty connection to test deferred constraint failure.
    portable = export_jsonl(seeded)
    entries = [json.loads(line) for line in portable.splitlines()]
    reading_line = next(item for item in entries[1:] if item["table"] == "reading_line")
    reading_line["row"]["reading_id"] = "unresolved-reference"
    with database(":memory:") as restored:
        with pytest.raises(IntegrityError):
            import_jsonl(restored, (json.dumps(item) for item in entries))
        assert restored.execute("SELECT count(*) FROM verse").fetchone()[0] == 0
        assert restored.execute("SELECT count(*) FROM search_token").fetchone()[0] == 0


def test_markdown_includes_originals_and_provenance(seeded):
    markdown = export_markdown(seeded)
    assert markdown.startswith("# Bayāz (بیاض)\n")
    for text in (
        "اہلِ دیر و حرم رہ گئے", "Tere diwane kam rah gae", "Tere deewane kam reh gaye",
        "Fana Nizami Kanpuri (accepted)", "Fana Bulandshahri (disputed)",
        "**English meaning**", "**Romantic love**", "**Spiritual love**", "Munni Begum", "#dair-o-haram",
    ):
        assert text in markdown


def test_jsonl_roundtrip_keeps_poem_and_mehfil_fields(seeded, tmp_path):
    fana = seeded.execute("SELECT id FROM person WHERE name = 'Fana Nizami Kanpuri'").fetchone()[0]
    with atomic(seeded):
        seeded.execute("UPDATE person SET place = 'Kanpur', capsule = 'Edited capsule' WHERE id = ?", (fana,))
    portable = export_jsonl(seeded)
    with database(tmp_path / "restored.db") as restored:
        import_jsonl(restored, portable)
        assert export_jsonl(restored) == portable
        person = restored.execute("SELECT * FROM person WHERE id = ?", (fana,)).fetchone()
        assert (person["lifespan"], person["place"], person["tradition"], person["capsule"]) == (
            "1922–1988", "Kanpur", "Urdu ghazal", "Edited capsule",
        )
        work = restored.execute("SELECT story, source_url FROM work WHERE id = ?",
                                (mehfil_id("work", "maula-maula-laakh-pukaare"),)).fetchone()
        assert work["story"].startswith("Baba Zaheen Shah Taji's kalam")
        assert work["source_url"].startswith("https://ajabshahar.com/songs/details/204")
        bulleh = get_verse(restored, mehfil_id("verse", "masjid-dhaa-de"))
        assert (bulleh["language"], bulleh["completeness"]) == ("pa", "partial")
        assert bulleh == get_verse(seeded, bulleh["id"])
        occurrence = dict(restored.execute("""
            SELECT bayaan, bayaan_ms, movement, sung_lines, callback_work_id FROM occurrence WHERE id = ?
        """, (mehfil_id("occurrence", "21"),)).fetchone())
        assert occurrence == {
            "bayaan": occurrence["bayaan"], "bayaan_ms": 1_848_000, "movement": "Mori Maala Tooti",
            "sung_lines": 1, "callback_work_id": None,
        }
        assert "hijaab-ul-akbar" in occurrence["bayaan"]
        callback = restored.execute("SELECT callback_work_id FROM occurrence WHERE id = ?",
                                    (mehfil_id("occurrence", "19"),)).fetchone()[0]
        assert callback == mehfil_id("work", "maula-maula-laakh-pukaare")
        assert restored.execute("PRAGMA foreign_key_check").fetchall() == []


def test_version_1_export_without_new_columns_takes_defaults(seeded):
    """Exports written before migration 007 lack the new columns and backfill Devanagari language + spans."""
    new_columns = {
        "person": {"lifespan", "place", "tradition", "capsule"}, "work": {"story", "source_url"},
        "verse": {"language"}, "occurrence": {"bayaan", "bayaan_ms", "movement", "sung_lines", "callback_work_id"},
    }
    entries = [json.loads(line) for line in export_jsonl(seeded).splitlines()]
    for entry in entries[1:]:
        for column in new_columns.get(entry["table"], ()):
            entry["row"].pop(column)
    # Also strip Devanagari verse_lexeme spans as a pre-v7 export would lack them.
    entries = [e for e in entries if not (e.get("table") == "verse_lexeme" and e["row"].get("script") == "hi")]
    with database(":memory:") as restored:
        counts = import_jsonl(restored, (json.dumps(entry) for entry in entries))
        assert counts["verse"] == SEED_VERSES
        langs = {row[0] for row in restored.execute("SELECT DISTINCT language FROM verse")}
        assert langs == {"hi", "ur"}
        assert restored.execute("SELECT count(*) FROM verse_lexeme WHERE script = 'hi'").fetchone()[0] > 0
        assert restored.execute("SELECT count(*) FROM occurrence WHERE movement IS NOT NULL").fetchone()[0] == 0


def test_markdown_includes_poems_poets_and_mehfil_timeline(seeded):
    markdown = export_markdown(seeded)
    for text in (
        "# Poems", "## Maula Maula Laakh Pukaare · Baba Zaheen Shah Taji", "# Poets", "## Bulleh Shah",
        "*1680–1757 · Kasur, Punjab · Punjabi Sufi · Qadiri*", "# Mehfils", f"(<{MEHFIL_URL}>)",
        "### Bridge · Mann ka manka", "12:03 · girah · sang 1 line · मस्जिद ढा दे", "> Bayaan (26:46): Musk is born",
        "· 12:03 · sang 1 line",
    ):
        assert text in markdown
