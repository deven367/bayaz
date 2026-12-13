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
from bayaz.seed import seed_verse_id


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
        assert counts["verse"] == 15
        assert counts["recording"] == 5
        assert counts["bookmark"] == 1
        assert counts["claim_evidence"] == 18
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
