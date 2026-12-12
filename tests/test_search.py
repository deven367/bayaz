import pytest

from bayaz.capture import CaptureInput, capture
from bayaz.domain import repository as repo
from bayaz.search.normalize import normalize, normalize_urdu
from bayaz.search.phonetic import phonetic
from bayaz.search.rank import search
from bayaz.seed import seed_verse_id


@pytest.mark.parametrize(("spelling", "variant", "key"), [
    ("dair", "der", "der"),
    ("diwane", "deewane", "diwane"),
    ("qadam", "kadam", "kadam"),
    ("khwaja", "khaja", "khaja"),
    ("ishq", "ishk", "ishk"),
    ("aaina", "aina", "aina"),
    ("diwane", "divane", "diwane"),
    ("diwane", "dīvāne", "diwane"),
    ("aaina", "ā.īna", "aina"),
    ("khwaja", "khvāja", "khaja"),
])
def test_phonetic_spellings(conn, spelling, variant, key):
    verse = capture(conn, CaptureInput(roman_lines=[spelling]))
    assert phonetic(spelling) == phonetic(variant) == key
    result = search(conn, variant)
    first = result["items"][0]
    assert first["verse"]["id"] == verse["id"]
    assert first["matched_text"] == spelling
    assert first["score"] == (85 if normalize(spelling) == normalize(variant) else 70)


@pytest.mark.parametrize("query", ["دیر و حرم", "dair o haram", "der haram", "dairoharam", "ahledairoharam"])
def test_izafat_and_urdu_find_matla(seeded, query):
    first = search(seeded, query)["items"][0]
    assert first["verse"]["id"] == seed_verse_id(1)
    assert first["matched_text"] in {"اہلِ دیر و حرم رہ گئے", "Ahl-e-dair-o-haram rah gae"}


def test_bilingual_lexemes_match_when_other_script_is_missing(seeded):
    roman = capture(seeded, CaptureInput(roman_lines=["Dair-o-haram"]))
    urdu = capture(seeded, CaptureInput(roman_lines=["A gloss"], urdu_lines=["دیر و حرم"]))
    for query, verse, text in [
        ("دیر و حرم", roman, "Dair-o-haram"), ("der haram", urdu, "دیر و حرم"),
    ]:
        match = next(item for item in search(seeded, query)["items"] if item["verse"]["id"] == verse["id"])
        assert match["score"] == 60
        assert match["match_kind"] == "cross-script"
        assert match["matched_text"] == text

    ids = {item["verse"]["id"] for item in search(seeded, "der haram")["items"]}
    assert seed_verse_id(10) not in ids


def test_performed_reading_is_searchable_and_favorite_bonus_applies(seeded):
    repo.record_event(seeded, seed_verse_id(1), "dil")
    item = search(seeded, "deewane kam reh gaye")["items"][0]
    assert item["score"] == 105
    assert item["match_kind"] == "exact"
    assert item["matched_text"] == "Tere deewane kam reh gaye"
    assert item["verse"]["roman_lines"][1] == "Tere diwane kam rah gae"


def test_trigram_approximation_and_short_prefix(conn):
    verse = capture(conn, CaptureInput(roman_lines=["Gulistan mein"]))
    for query in ("gulistam", "gu"):
        item = search(conn, query)["items"][0]
        assert item["verse"]["id"] == verse["id"]
        assert item["score"] == 40
        assert item["match_kind"] == "approximate"


def test_query_punctuation_does_not_become_fts_syntax(seeded):
    assert search(seeded, '" * ()')["items"] == []
    assert search(seeded, '"der" haram')['items'][0]["verse"]["id"] == seed_verse_id(1)
    assert search(seeded, 'dair NOT haram')['items'] == []


def test_urdu_normalization_keeps_meaningful_letters():
    assert normalize_urdu("ـكِيـا، يَہ") == "کیا یہ"
    assert normalize_urdu("ے ی ھ ہ") == "ے ی ھ ہ"
    assert phonetic("meñ meyn khwāja") == "men meyn khaja"
