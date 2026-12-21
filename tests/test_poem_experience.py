from contextlib import closing

from fastapi.testclient import TestClient
import pytest

from bayaz.app import create_app
from bayaz.db import MIGRATIONS, connect, database
from bayaz.domain import repository as repo
from bayaz.search.index import lexeme_key, lexeme_patterns
from bayaz.search.rank import search
from bayaz.seed import FANA, MEHFIL_URL, load_seed, mehfil_id, seed_verse_id

MAULA = mehfil_id("work", "maula-maula-laakh-pukaare")
GAGRI = mehfil_id("work", "bhala-hua-mori-gagri-phooti")
RECORDING = mehfil_id("recording", "1")


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "poem.db"
    with database(path) as connection:
        load_seed(connection)
    return path


@pytest.fixture
def client(path, tmp_path):
    with TestClient(create_app(path, tmp_path / "no-web")) as test_client:
        yield test_client


def assert_spans_point_at_their_words(conn, verse):
    lines = {(reading["id"], line["line_no"], line["script"]): line["text"]
             for reading in verse["readings"] for line in reading["lines"]}
    patterns = {script: lexeme_patterns(conn, script) for script in ("roman", "ur", "hi")}
    for span in verse["lexeme_spans"]:
        text = lines[span["reading_id"], span["line_no"], span["script"]]
        word = text[span["start_char"]:span["end_char"]]
        assert span["lexeme_id"] in patterns[span["script"]][lexeme_key(word, span["script"])], word


def test_works_list_and_full_poem(client, path):
    works = {work["id"]: work for work in client.get("/api/works").json()["items"]}
    assert len(works) == 3
    maula = works[MAULA]
    assert maula["poet"]["name"] == "Baba Zaheen Shah Taji"
    assert (maula["form"], maula["language"], maula["verse_count"], maula["recording_count"]) == ("kalam", "ur", 6, 1)
    assert maula["story_excerpt"].endswith("…") and "story" not in maula
    assert maula["preview"]["lines"]["roman"][0] == "Ab lafz-o-bayaan sab khatm hue"
    assert len(maula["preview"]["lines"]["hi"]) == 4
    assert maula["recordings"][0]["recording_id"] == RECORDING
    ahl = next(work for work in works.values() if work["title"] == "Ahl-e-Dair-o-Haram Rah Gae")
    assert ahl["poet"]["name"] == FANA and ahl["recording_count"] == 3

    poem = client.get(f"/api/works/{MAULA}").json()
    assert poem["story"].startswith("Baba Zaheen Shah Taji's kalam")
    assert poem["poet"]["lifespan"] == "1902–1978"
    assert [verse["position"] for verse in poem["verses"]] == [1, 2, 3, 4, 5, 6]
    firsts = [verse["readings"][0]["lines"][0]["text"] for verse in poem["verses"]]
    assert [first.split()[0] for first in firsts] == ["अब", "एक", "मौला", "शोला", "जो", "इस्म"]
    refrain = poem["verses"][2]
    assert [reading["kind"] for reading in refrain["readings"]] == ["published", "performed"]
    assert any(line["text"].startswith("Lafzon se hum behal") for line in refrain["readings"][1]["lines"])
    assert refrain["work_siblings"] == []
    assert {recording["start_ms"] for recording in refrain["recordings"]} == {150_000, 280_000, 1_792_000}
    ism = poem["verses"][5]
    assert {span["headword_roman"] for span in ism["lexeme_spans"]} == {"ism", "qaane", "musamma"}
    assert {span["script"] for span in ism["lexeme_spans"]} == {"hi", "roman"}
    with database(path) as conn:
        for verse in poem["verses"]:
            assert_spans_point_at_their_words(conn, verse)
    assert client.get("/api/works/missing").status_code == 404


def test_mehfil_keeps_sung_order_girahs_and_partial_quotes(client):
    listing = next(item for item in client.get("/api/recordings").json()["items"] if item["id"] == RECORDING)
    assert (listing["occurrence_count"], listing["verse_count"], listing["duration_label"]) == (25, 22, "35:08")
    assert set(listing["languages"]) == {"ur", "hi", "pa"}
    assert [work["id"] for work in listing["anchor_works"]] == [MAULA, GAGRI]
    assert {poet["name"] for poet in listing["poets"]} == {
        "Baba Zaheen Shah Taji", "Kabir", "Bulleh Shah", "Kamaal Das", "Sultan Bahu",
    }

    mehfil = client.get(f"/api/recordings/{RECORDING}").json()
    assert (mehfil["url"], mehfil["date"], mehfil["venue"]) == (MEHFIL_URL, "2006-11", "Sanskriti Kendra, New Delhi")
    assert mehfil["voices"]["unattributed_count"] == 1
    occurrences = mehfil["occurrences"]
    assert [item["seq"] for item in occurrences] == list(range(1, 26))
    starts = [item["start_ms"] for item in occurrences]
    assert starts == sorted(starts) and occurrences[-1]["end_ms"] == 2_108_000
    by_time = {item["timestamp_label"]: item for item in occurrences}
    assert by_time["5:02"]["verse"]["id"] == mehfil_id("verse", "paani")
    assert by_time["7:48"]["verse"]["id"] == mehfil_id("verse", "shola")
    assert by_time["4:40"]["reading_kind"] == "performed"

    for label, sung, full in (("12:03", "Masjid dhaa de", "Rabb dilaan vich rehnda"),
                              ("30:45", "Ilmo bas kariye", "Ikko alif tere darkaar")):
        quote = by_time[label]
        verse = quote["verse"]
        assert (quote["role"], quote["sung_lines"], quote["reading_kind"]) == ("girah", 1, "performed")
        assert (verse["completeness"], verse["language"], verse["poet"]["name"]) == ("partial", "pa", "Bulleh Shah")
        performed = next(reading for reading in verse["readings"] if reading["id"] == quote["reading_id"])
        published = verse["readings"][0]
        assert published["id"] == verse["preferred_reading_id"] and published["kind"] == "published"
        assert [line["text"] for line in performed["lines"] if line["script"] == "roman"][0].startswith(sung)
        assert [line["text"] for line in published["lines"] if line["script"] == "roman"][-1].endswith(full)
    assert by_time["30:45"]["bayaan_label"] == "30:48"
    assert "Al-ilm-o-hijaab-ul-akbar" in by_time["30:45"]["bayaan"]

    kamaal = by_time["16:15"]
    assert [(claim["person_name"], claim["status"]) for claim in kamaal["verse"]["claims"]] == [
        ("Kamaal Das", "traditional"), ("Kabir", "disputed"),
    ]
    assert kamaal["verse"]["claims"][0]["evidence"][0]["locator"] == "16:19"
    bahu = by_time["24:41"]
    assert bahu["bayaan_label"] == "26:46" and bahu["movement"] == "Sultan Bahu · Alif Allah"
    assert len(bahu["verse"]["readings"][0]["lines"]) == 16
    callback = by_time["29:52"]
    assert (callback["role"], callback["callback_work_id"], callback["callback_work_title"]) == (
        "repetition", MAULA, "Maula Maula Laakh Pukaare",
    )
    qatra = by_time["31:09"]["verse"]
    assert qatra["poet"] is None and qatra["claims"] == []
    assert any("Attribution open" in note["body"] for note in qatra["interpretations"])
    assert client.get("/api/recordings/missing").status_code == 404


def test_people_lughat_and_today_context(client):
    bulleh = client.get("/api/people/Bulleh Shah").json()
    assert (bulleh["lifespan"], bulleh["place"]) == ("1680–1757", "Kasur, Punjab")
    assert "Bulle Shah" in bulleh["variants"]
    assert bulleh["verse_count"] == 2
    assert all(len(verse["lines"]["roman"]) == 2 for verse in bulleh["verses"])
    assert client.get(f"/api/people/{bulleh['id']}").json()["id"] == bulleh["id"]
    kabir = client.get("/api/people/kabir").json()
    assert {work["title"] for work in kabir["works"]} == {"Bhala Hua Mori Gagri Phooti"}
    assert any(claim["status"] == "disputed" for claim in kabir["other_claims"])
    performer = client.get("/api/people/Fareed Ayaz & Abu Muhammad").json()
    assert any(item["recording_id"] == RECORDING for item in performer["performances"])
    assert client.get("/api/people/nobody").status_code == 404

    lexemes = {entry["headword_roman"]: entry for entry in client.get("/api/lughat").json()["items"]}
    assert {"ism", "musamma", "qaane", "keeli", "gagri", "nafi-asbaat", "manka", "qatra", "bisraam"} <= set(lexemes)
    qatra = client.get(f"/api/lughat/{lexemes['qatra']['id']}").json()
    assert qatra["headword_hi"] == "क़तरा"
    assert {verse["id"] for verse in qatra["verses"]} == {seed_verse_id(12), mehfil_id("verse", "qatra")}
    assert "Mirza Ghalib" in qatra["poets"]
    ghalib = next(verse for verse in qatra["verses"] if verse["id"] == seed_verse_id(12))
    assert {span["script"] for span in ghalib["spans"]} == {"hi", "roman", "ur"}
    assert {span["text"] for span in ghalib["spans"]} == {"qatra", "क़तरा", "قطرہ"}
    assert client.get("/api/lughat/missing").status_code == 404



def test_today_opens_as_poem_and_mehfil(client, path):
    with database(path) as conn:
        conn.execute("INSERT INTO daily_selection (date, ordinal, verse_id, reason, pool) VALUES (?, 0, ?, ?, ?)",
                     ("2026-12-20", mehfil_id("verse", "maula"), "Test", "familiar"))
    today = client.get("/api/today", params={"date": "2026-12-20"}).json()
    assert today["verse"]["id"] == mehfil_id("verse", "maula")
    assert (today["work_id"], today["work_title"]) == (MAULA, "Maula Maula Laakh Pukaare")
    assert (today["recording_id"], today["start_ms"]) == (RECORDING, 150_000)
    assert today["recording_title"].startswith("'Maula Maula Laakh Pukaare'")
    assert (today["reason"], today["pool"]) == ("Test", "familiar")


def test_edit_verse_work_and_notes(client):
    verse = client.post("/api/capture", json={"roman_lines": ["Ek naya sher"], "hindi_lines": ["एक नया शेर"]}).json()
    assert (verse["language"], verse["completeness"], verse["kind"]) == ("hi", "partial", "misra")
    path = f"/api/verses/{verse['id']}"
    edited = client.patch(path, json={"language": "ur", "completeness": "complete"}).json()
    assert (edited["language"], edited["completeness"]) == ("ur", "complete")

    # Attaching at a taken position shifts the later verses down.
    moved = client.patch(path, json={"work_id": MAULA, "position": 3, "role": "girah"}).json()
    assert (moved["work"]["id"], moved["position"], moved["role"]) == (MAULA, 3, "girah")
    positions = {v["id"]: v["position"] for v in client.get(f"/api/works/{MAULA}").json()["verses"]}
    assert positions[mehfil_id("verse", "maula")] == 4 and positions[mehfil_id("verse", "ism")] == 7
    assert client.patch(path, json={"position": 1}).json()["position"] == 1
    renamed = client.patch(path, json={"work_title": "Naya kalam"}).json()
    assert renamed["work"]["title"] == "Naya kalam" and renamed["position"] == 1
    assert len(client.get(f"/api/works/{MAULA}").json()["verses"]) == 6
    assert client.patch(path, json={"work_id": None}).json()["work"] is None
    assert client.patch(path, json={"position": 2}).status_code == 422
    assert client.patch(path, json={"work_id": "missing"}).status_code == 404
    assert client.patch(path, json={"completeness": "half"}).status_code == 422
    assert client.patch(path, json={"language": "Urdu!"}).status_code == 422
    assert client.patch("/api/verses/missing", json={"language": "ur"}).status_code == 404

    work = client.patch(f"/api/works/{GAGRI}", json={"behr": "doha metre", "story": "A shorter story."}).json()
    assert (work["behr"], work["story"]) == ("doha metre", "A shorter story.")
    assert work["title"] == "Bhala Hua Mori Gagri Phooti" and len(work["verses"]) == 10
    assert client.patch(f"/api/works/{GAGRI}", json={"title": " "}).status_code == 422
    assert client.patch(f"/api/works/{GAGRI}", json={"title": None}).status_code == 422
    assert client.patch(f"/api/works/{GAGRI}", json={"source_url": "ftp://x"}).status_code == 422
    assert client.patch("/api/works/missing", json={"behr": "x"}).status_code == 404

    note = client.post(path + "/interpretations", json={"kind": "personal", "body": "First"}).json()
    changed = client.patch(f"/api/interpretations/{note['id']}", json={"body": "Second", "kind": "commentary"}).json()
    assert (changed["body"], changed["kind"], changed["verse_id"]) == ("Second", "commentary", verse["id"])
    assert client.patch(f"/api/interpretations/{note['id']}", json={"body": ""}).status_code == 422
    assert client.delete(f"/api/interpretations/{note['id']}").json() == {"ok": True}
    assert client.delete(f"/api/interpretations/{note['id']}").status_code == 404
    assert client.patch("/api/interpretations/missing", json={"body": "x"}).status_code == 404

    motifs = client.post(path + "/motifs", json={"label": "#Ism o Musamma"}).json()["motifs"]
    assert [motif["slug"] for motif in motifs] == ["ism-o-musamma"]
    assert client.post(path + "/motifs", json={"label": "###"}).status_code == 422
    assert client.delete(path + "/motifs/ism-o-musamma").json() == {"ok": True}
    assert client.delete(path + "/motifs/ism-o-musamma").status_code == 404
    assert client.get(path).json()["motifs"] == []


def test_complete_a_partly_sung_verse(client):
    verse = client.post("/api/capture", json={
        "roman_lines": ["Masjid dhaa de, mandir dhaa de"], "hindi_lines": ["मस्जिद ढा दे, मंदिर ढा दे"],
        "recording_performer": "Singer", "recording_url": "https://youtu.be/partialQuote?t=60",
        "occurrence_role": "girah",
    }).json()
    performed_id = verse["preferred_reading_id"]
    completed = client.post(f"/api/verses/{verse['id']}/complete", json={
        "roman_lines": ["Masjid dhaa de, mandir dhaa de", "Par kisi da dil na dhaavin, Rabb dilaan vich rehnda"],
        "hindi_lines": ["मस्जिद ढा दे, मंदिर ढा दे", "पर किसी दा दिल ना ढावीं, रब दिलां विच रहन्दा"],
        "source_title": "Printed couplet", "source_url": "https://example.org/bulleh",
    }).json()
    assert (completed["kind"], completed["completeness"]) == ("sher", "partial")
    published = completed["readings"][0]
    assert published["id"] == completed["preferred_reading_id"] != performed_id
    assert (published["kind"], published["source_label"]) == ("published", "Printed couplet")
    occurrence = completed["recordings"][0]
    # The sung line stays on the occurrence (captures store it as a remembered reading).
    assert (occurrence["reading_id"], occurrence["reading_kind"], occurrence["sung_lines"]) == (
        performed_id, "remembered", 1,
    )
    assert (occurrence["start_ms"], occurrence["timestamp_label"]) == (60_000, "1:00")
    # The seeded Bulleh Shah couplet shares this line, so both verses match.
    hits = client.get("/api/search", params={"q": "rabb dilaan vich rehnda"}).json()["items"]
    assert verse["id"] in {hit["verse"]["id"] for hit in hits}
    assert next(hit for hit in hits if hit["verse"]["id"] == verse["id"])["score"] == 100
    assert client.post(f"/api/verses/{verse['id']}/complete", json={"roman_lines": []}).status_code == 422
    assert client.post("/api/verses/missing/complete", json={"roman_lines": ["x"]}).status_code == 404


def test_migration_007_backfills_language_and_devanagari_spans(tmp_path):
    path = tmp_path / "v6.db"
    with closing(connect(path)) as old:
        for migration in sorted(MIGRATIONS.glob("00[1-6]_*.sql")):
            old.executescript(migration.read_text(encoding="utf-8"))
        old.execute("PRAGMA user_version = 6")
        old.executescript("""
            INSERT INTO lexeme (id, headword_roman, headword_ur, headword_hi, gloss)
                VALUES ('gagri', 'gagri', 'گگری', 'गगरी', 'pitcher');
            INSERT INTO verse (id, kind) VALUES ('v', 'misra');
            INSERT INTO reading (id, verse_id, kind) VALUES ('r', 'v', 'performed');
            UPDATE verse SET preferred_reading_id = 'r' WHERE id = 'v';
            INSERT INTO reading_line VALUES ('r', 1, 'hi', 'भला हुआ मोरी गगरी फूटी');
            INSERT INTO verse_lexeme (verse_id, reading_id, line_no, script, lexeme_id, start_char, end_char)
                VALUES ('v', 'r', 1, 'hi', 'gagri', 0, 3);
        """)
    with database(path) as conn:
        verse = repo.get_verse(conn, "v")
        assert verse["language"] == "hi"
        # A stale span is replaced by one that points at the word in the stored line.
        line = "भला हुआ मोरी गगरी फूटी"
        start = line.index("गगरी")
        assert [(span["start_char"], span["end_char"]) for span in verse["lexeme_spans"]] == [(start, start + 4)]
        assert {row[1] for row in conn.execute("PRAGMA table_info(occurrence)")} >= {
            "bayaan", "bayaan_ms", "movement", "sung_lines", "callback_work_id",
        }
        assert search(conn, "गगरी")["items"][0]["verse"]["id"] == "v"


def test_listen_event_and_dense_reordering(client):
    work_id = mehfil_id("work", "maula-maula-laakh-pukaare")
    other_work = mehfil_id("work", "bhala-hua-mori-gagri-phooti")
    work = client.get(f"/api/works/{work_id}").json()
    orig_ids = [v["id"] for v in work["verses"]]
    v3 = orig_ids[2]
    assert client.post(f"/api/verses/{v3}/listen").status_code == 200
    assert client.post("/api/verses/missing/listen").status_code == 404
    assert client.patch(f"/api/verses/{v3}", json={"work_id": work_id, "position": 5}).status_code == 200
    after = client.get(f"/api/works/{work_id}").json()["verses"]
    assert [v["position"] for v in after] == list(range(1, len(after) + 1))
    # Moving verse 3 to position 5 lands it strictly at index 4 (5th slot).
    assert [v["id"] for v in after] == [orig_ids[0], orig_ids[1], orig_ids[3], orig_ids[4], v3, orig_ids[5]]
    # Moving a verse to another work compacts the source work densely too.
    assert client.patch(f"/api/verses/{v3}", json={"work_id": other_work, "position": 1}).status_code == 200
    remaining = client.get(f"/api/works/{work_id}").json()["verses"]
    assert [v["position"] for v in remaining] == list(range(1, len(remaining) + 1))


def test_complete_edit_replaces_in_place_and_never_overwrites_sung_reading(client):
    verse = client.post("/api/capture", json={
        "roman_lines": ["Line one", "Line two"],
        "recording_performer": "Singer",
        "recording_url": "https://youtu.be/keepSung?t=15",
    }).json()
    sung_id = verse["preferred_reading_id"]
    # Add a second remembered reading so reading_count > 1 before completing.
    assert client.post(f"/api/verses/{verse['id']}/readings", json={
        "kind": "remembered", "roman_lines": ["Line one alt", "Line two alt"],
    }).status_code == 200
    res = client.post(f"/api/verses/{verse['id']}/complete", json={
        "roman_lines": ["Line one edited", "Line two edited"],
        "source_title": "Diwan",
    }).json()
    assert res["completeness"] == "complete"
    # Sung occurrence reading stays untouched; new published completion is separate.
    sung_reading = next(r for r in res["readings"] if r["id"] == sung_id)
    assert [l["text"] for l in sung_reading["lines"]] == ["Line one", "Line two"]
    count_after_first = len(res["readings"])
    # Editing the same source updates the unlinked published completion in place.
    res2 = client.post(f"/api/verses/{verse['id']}/complete", json={
        "roman_lines": ["Line one final", "Line two final"],
        "source_title": "Diwan",
    }).json()
    assert len(res2["readings"]) == count_after_first
    assert any(l["text"] == "Line one final" for l in res2["readings"][0]["lines"])


def test_seed_upgrades_raw_dump_but_preserves_legitimate_girah_and_bookmarks(tmp_path):
    from bayaz.capture import YouTubeAdd, add_youtube
    from bayaz.seed import MEHFIL_TITLE, MEHFIL_URL, PERFORMER
    with database(tmp_path / "preexisting.db") as conn:
        dump = add_youtube(conn, YouTubeAdd(
            url=MEHFIL_URL,
            title="Farid Ayaz & Abu Mohammed",
            performer="Farid Ayaz & Abu Mohammed",
            hindi_lines=[f"पंक्ति {i}" for i in range(1, 61)],
            starts_ms=[1000],
        ))
        dump_verse_id = dump["id"]
        # Also add a real 11-line girah with a bookmark — must NOT be deleted!
        girah = add_youtube(conn, YouTubeAdd(
            url=MEHFIL_URL,
            title="Farid Ayaz & Abu Mohammed",
            performer="Farid Ayaz & Abu Mohammed",
            hindi_lines=[f"गिरह {i}" for i in range(1, 12)],
            starts_ms=[90000],
        ))
        girah_occ = conn.execute("SELECT id FROM occurrence WHERE verse_id = ?", (girah["id"],)).fetchone()[0]
        with conn:
            conn.execute("UPDATE occurrence SET role = 'girah', note = 'Real girah' WHERE id = ?", (girah_occ,))
            conn.execute(
                "INSERT INTO bookmark (id, occurrence_id, anchor_ms, note) VALUES ('bm-1', ?, 90000, 'Keep me')",
                (girah_occ,),
            )
        load_seed(conn)
        rec_id = conn.execute("SELECT id FROM recording WHERE url = ?", (MEHFIL_URL,)).fetchone()[0]
        rec = repo.get_recording(conn, rec_id)
        assert rec["title"] == MEHFIL_TITLE
        assert rec["performer"] == PERFORMER
        # Raw 60-line dump occurrence detached, legitimate girah + bookmark preserved alongside the 25 seeded ones.
        assert rec["occurrence_count"] == 26
        assert conn.execute("SELECT 1 FROM verse WHERE id = ?", (dump_verse_id,)).fetchone() is not None
        assert conn.execute("SELECT 1 FROM occurrence WHERE id = ?", (girah_occ,)).fetchone() is not None
        assert conn.execute("SELECT 1 FROM bookmark WHERE id = 'bm-1'").fetchone() is not None


def test_legacy_import_backfills_hi_when_preferred_reading_is_roman(tmp_path):
    import json
    from bayaz.export import export_jsonl, import_jsonl
    with database(tmp_path / "src.db") as conn:
        v = repo.get_verse(conn, "v1") if False else None
        with conn:
            conn.execute("INSERT INTO verse (id, kind, language) VALUES ('v1', 'sher', 'hi')")
            conn.execute("INSERT INTO reading (id, verse_id, kind) VALUES ('r-hi', 'v1', 'performed')")
            conn.execute("INSERT INTO reading (id, verse_id, kind) VALUES ('r-rom', 'v1', 'published')")
            conn.execute("UPDATE verse SET preferred_reading_id = 'r-rom' WHERE id = 'v1'")
            conn.execute("INSERT INTO reading_line VALUES ('r-hi', 1, 'hi', 'भला हुआ मोरी गगरी फूटी')")
            conn.execute("INSERT INTO reading_line VALUES ('r-rom', 1, 'roman', 'Bhala hua mori gagri phooti')")
        entries = [json.loads(line) for line in export_jsonl(conn).splitlines()]
    for entry in entries[1:]:
        if entry["table"] == "verse":
            entry["row"].pop("language", None)
    with database(":memory:") as restored:
        import_jsonl(restored, (json.dumps(e) for e in entries))
        assert restored.execute("SELECT language FROM verse WHERE id = 'v1'").fetchone()[0] == "hi"


def test_place_credit_requires_colon():
    from bayaz.youtube import parse_description_credits
    assert parse_description_credits("Place-names of northern India\n")["location"] is None
    assert parse_description_credits("Place: Sanskriti Kendra, New Delhi\n")["location"] == "Sanskriti Kendra, New Delhi"
