import json

from bayaz.cli import main, print_today
from bayaz.domain import repository as repo
from bayaz.export import export_jsonl, export_markdown, import_jsonl
from bayaz.search.rank import search
from bayaz.seed import load_seed, seed_verse_id


def test_every_starter_reading_has_devanagari_roman_and_an_english_meaning(seeded):
    starters = {seed_verse_id(index) for index in range(1, 16)}
    for verse in repo.list_verses(seeded)["items"]:
        assert verse["literal"]
        assert verse["hindi_lines"] and verse["roman_lines"]
        if verse["id"] not in starters:
            continue  # Mehfil verses run from one sung line to an eight-line abyat.
        for reading in repo.get_verse(seeded, verse["id"])["readings"]:
            for script in ("hi", "roman"):
                assert [line["line_no"] for line in reading["lines"] if line["script"] == script] == [1, 2]
    assert all(entry["headword_hi"] for entry in repo.list_lexemes(seeded))
    assert search(seeded, "नक़्श-ए-क़दम")["items"]
    verse_id = seed_verse_id(1)
    repo.record_event(seeded, verse_id, "dil")
    assert repo.dashboard_stats(seeded)["most_loved"][0]["first_line"].startswith("अहल")


def test_reseed_preserves_custom_text_and_backfills_missing_meaning(seeded):
    verse_id = seed_verse_id(13)
    seeded.execute("DELETE FROM interpretation WHERE verse_id = ?", (verse_id,))
    repo.add_interpretation(seeded, verse_id, "personal", "My own note", None)
    seeded.execute("UPDATE lexeme SET headword_hi = 'मेरा शब्द' WHERE headword_roman = 'dair'")
    assert load_seed(seeded) == 0
    verse = repo.get_verse(seeded, verse_id)
    assert {note["kind"] for note in verse["interpretations"]} == {"personal", "literal"}
    assert any(entry["headword_hi"] == "मेरा शब्द" for entry in verse["lexemes"])
    seeded.execute("UPDATE interpretation SET body = 'My translation' WHERE verse_id = ? AND kind = 'literal'", (verse_id,))
    snapshot = export_jsonl(seeded)
    assert load_seed(seeded) == 0
    assert export_jsonl(seeded) == snapshot


def test_old_glossary_import_allows_missing_devanagari(conn):
    old = {"id": "old", "headword_roman": "dair", "headword_ur": "دیر", "origin": "Arabic",
           "gloss": "temple", "resonance": None}
    import_jsonl(conn, map(json.dumps, [{"format": "bayaz", "version": 1}, {"table": "lexeme", "row": old}]))
    assert repo.list_lexemes(conn)[0]["headword_hi"] is None


def test_reading_order_in_terminal_and_markdown(seeded, capsys):
    verse = repo.get_verse(seeded, seed_verse_id(1))
    print_today({"verse": verse, "date": "2026-12-12", "reason": "Test"})
    for text in (capsys.readouterr().out, export_markdown(seeded)):
        assert text.index("दीवाने कम") < text.index("Ahl-e-dair") < text.index("The people of the temple") < text.index("اہلِ دیر")


def test_cli_capture_and_search_in_reading_order(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("BAYAZ_DB_PATH", str(tmp_path / "cli.db"))
    assert main(["capture", "--hindi", "आईना", "--roman", "Aaina", "--literal", "Mirror"]) == 0
    assert main(["search", "aaina"]) == 0
    text = capsys.readouterr().out
    assert text.index("आईना") < text.index("Aaina") < text.index("Mirror")
