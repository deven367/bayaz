from fastapi.testclient import TestClient
import pytest

from bayaz.app import create_app
from bayaz.db import database
from bayaz.seed import FANA, load_seed, seed_verse_id
from conftest import SEED_VERSES

DATE = "2026-12-07"
DETAIL_FIELDS = {
    "id", "kind", "language", "completeness", "preferred_reading_id", "work", "position", "role", "poet",
    "dil_count", "last_visited_at", "readings", "claims", "interpretations", "motifs", "lexemes",
    "lexeme_spans", "recordings", "work_siblings",
}
SUMMARY_FIELDS = {
    "id", "kind", "language", "completeness", "roman_lines", "urdu_lines", "hindi_lines", "lines", "literal",
    "poet_id", "poet_name", "attribution_status", "work_id", "work_title", "position", "role", "radif", "motifs",
    "dil_count", "has_variants", "recording_count",
}
TODAY_FIELDS = {
    "date", "verse", "reason", "pool", "work_id", "work_title", "recording_id", "recording_title",
    "occurrence_id", "start_ms",
}


@pytest.fixture
def client(tmp_path):
    path = tmp_path / "api.db"
    with database(path) as connection:
        load_seed(connection)
    with TestClient(create_app(path, tmp_path / "no-web")) as test_client:
        yield test_client


def test_today_endpoints_and_empty_library(client, tmp_path):
    first = client.get("/api/today", params={"date": DATE}).json()
    assert set(first) == TODAY_FIELDS
    assert first["date"] == DATE
    assert set(first["verse"]) == DETAIL_FIELDS
    assert client.get("/api/today", params={"date": DATE}).json() == first
    second = client.post("/api/today/next", params={"date": DATE}).json()
    assert second["verse"]["id"] != first["verse"]["id"]
    assert client.get("/api/today", params={"date": DATE}).json() == second
    assert client.get("/api/today", params={"date": "next Tuesday"}).status_code == 422
    with TestClient(create_app(tmp_path / "empty.db", tmp_path / "absent")) as empty:
        result = empty.get("/api/today").json()
        assert result["verse"] is None
        assert result["pool"] == "empty"


def test_verse_listing_search_and_detail(client):
    page = client.get("/api/verses", params={"limit": 1, "offset": 1}).json()
    assert page["total"] == SEED_VERSES
    assert len(page["items"]) == 1
    assert set(page["items"][0]) == SUMMARY_FIELDS
    assert page["items"][0]["id"] == seed_verse_id(2)

    matla = client.get(f"/api/verses/{seed_verse_id(1)}").json()
    assert set(matla) == DETAIL_FIELDS
    assert set(matla["work"]) == {
        "id", "title", "form", "language", "radif", "qafiya_family", "behr", "story", "source_url",
    }
    assert set(matla["readings"][0]) == {"id", "kind", "source_label", "lines"}
    assert set(matla["readings"][0]["lines"][0]) == {"line_no", "script", "text"}
    assert set(matla["claims"][0]) == {"id", "relation", "person_name", "status", "rationale", "evidence"}
    assert set(matla["claims"][0]["evidence"][0]) == {"source_title", "url", "stance", "locator"}
    assert set(matla["work_siblings"][0]) == {
        "id", "position", "role", "language", "completeness", "hindi_first_line", "roman_first_line",
        "urdu_first_line", "lines", "recording_count",
    }
    assert set(matla["recordings"][0]) == {
        "occurrence_id", "recording_id", "performance_id", "verse_id", "reading_id", "reading_kind", "performer",
        "performer_id", "title", "recording_title", "url", "provider", "external_id", "duration_ms",
        "performance_title", "date", "venue", "performance_notes", "seq", "role", "start_ms", "end_ms", "note",
        "bayaan", "bayaan_ms", "movement", "sung_lines", "callback_work_id", "callback_work_title",
        "timestamp_label", "bayaan_label",
    }
    assert [sibling["position"] for sibling in matla["work_siblings"]] == list(range(2, 10))

    filters = {"motif": "dair-o-haram", "poet": FANA, "work_id": matla["work"]["id"]}
    listing = client.get("/api/verses", params=filters).json()
    assert listing["total"] == 2
    result = client.get("/api/search", params={"q": "der haram"}).json()
    assert set(result) == {"query", "normalized", "phonetic", "items"}
    item = result["items"][0]
    assert set(item) == {"verse", "score", "match_kind", "matched_text"}
    assert set(item["verse"]) == SUMMARY_FIELDS
    assert item["verse"]["id"] == matla["id"]
    assert item["verse"]["literal"].startswith("The people of the temple")
    assert matla["work_siblings"][0]["hindi_first_line"] == page["items"][0]["hindi_lines"][0]
    assert client.get("/api/verses/unknown").status_code == 404


def test_capture_and_all_mutations(client):
    capture = client.post("/api/capture", json={
        "roman_lines": ["Dair se guzre", "Aaina dekha"],
        "urdu_lines": ["دیر سے گزرے", "آئینہ دیکھا"],
        "poet_name": "Example Poet", "attribution_status": "supported", "source_title": "Notebook",
        "work_title": "Test work", "radif": "dekha", "reading_kind": "remembered",
        "literal": "A literal reading.", "majazi": "A metaphorical reading.",
        "haqiqi": "A devotional reading.", "personal_note": "A note.", "motifs": ["#Aaina"],
        "recording_performer": "Artist", "recording_url": "https://youtu.be/apiExample?t=860",
        "occurrence_role": "girah",
    })
    assert capture.status_code == 201
    detail = capture.json()
    path = f"/api/verses/{detail['id']}"
    assert set(detail) == DETAIL_FIELDS
    assert {interpretation["kind"] for interpretation in detail["interpretations"]} == {
        "literal", "majazi", "haqiqi", "personal",
    }
    assert len(detail["lexemes"]) == 2
    assert detail["recordings"][0]["timestamp_label"] == "14:20"
    assert client.post(path + "/dil").json() == {"dil_count": 1}
    assert client.post(path + "/visit").json() == {"ok": True}
    assert client.get(path).json()["last_visited_at"]

    interpretation = client.post(path + "/interpretations", json={
        "kind": "commentary", "body": "A revised note.", "author": "Reader",
    }).json()
    assert set(interpretation) == {"id", "kind", "body", "author", "created_at"}
    assert interpretation["author"] == "Reader"

    reading = client.post(path + "/readings", json={
        "kind": "performed", "source_label": "Live", "roman_lines": ["Aaina dekha naya"],
        "make_preferred": True,
    }).json()
    assert client.get(path).json()["preferred_reading_id"] == reading["id"]
    assert client.get("/api/search", params={"q": "aaina dekha naya"}).json()["items"][0]["verse"]["id"] == detail["id"]

    occurrence = client.post(path + "/recordings", json={
        "performer": "Another Artist", "title": "Live", "url": "https://youtu.be/apiOther",
        "timestamp": "14m20s", "role": "repetition", "note": "Reprise",
    }).json()
    assert occurrence["role"] == "repetition"
    assert occurrence["start_ms"] == 860_000

    claim = client.post(path + "/claims", json={
        "person_name": "Another Poet", "status": "disputed", "rationale": "Conflicting credit",
        "source_title": "Programme", "source_url": "https://example.org/programme", "stance": "contradicting",
    }).json()
    assert claim["status"] == "disputed"
    assert claim["evidence"][0]["stance"] == "contradicting"
    assert client.get(path).json()["claims"][0]["person_name"] == "Example Poet"


def test_directories_exports_stats_and_validation(client):
    assert client.get("/").json() == {"status": "ok", "service": "bayaz"}
    motif = client.get("/api/motifs").json()["items"][0]
    assert set(motif) == {"id", "slug", "label", "verse_count"}
    poet = client.get("/api/poets").json()["items"][0]
    assert set(poet) == {"id", "name", "takhallus", "verse_count"}
    keys = {"id", "headword_roman", "headword_ur", "headword_hi", "origin", "gloss", "resonance", "verses"}
    lexeme = next(x for x in client.get("/api/lughat").json()["items"] if x["headword_roman"] == "deewane")
    assert set(lexeme) == keys
    assert lexeme["headword_hi"] == "दीवाने"
    assert lexeme["verses"][0]["hindi_first_line"]
    assert set(lexeme["verses"][0]) == {"id", "hindi_first_line", "roman_first_line", "urdu_first_line", "poet_name"}

    assert client.get("/api/stats").json()["verses"] == SEED_VERSES
    jsonl = client.get("/api/export/jsonl")
    assert jsonl.headers["content-type"].startswith("application/x-ndjson")
    assert '"version": 1' in jsonl.text
    markdown = client.get("/api/export/markdown")
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "Fana Bulandshahri" in markdown.text

    assert client.post("/api/capture", json={"roman_lines": []}).status_code == 422
    assert client.post("/api/capture", json={"roman_lines": ["   "]}).status_code == 422
    assert client.post("/api/capture", json={"roman_lines": ["x"], "motifs": ["###"]}).status_code == 422
    assert client.post("/api/verses/missing/dil").status_code == 404
    assert client.get("/api/stats").json()["verses"] == SEED_VERSES


def test_static_web_mount_does_not_shadow_api(tmp_path):
    web = tmp_path / "static"
    web.mkdir()
    (web / "index.html").write_text("<h1>Bayāz</h1>", encoding="utf-8")
    (web / "style.css").write_text("body { color: black; }", encoding="utf-8")
    with TestClient(create_app(tmp_path / "static.db", web)) as client:
        assert "<h1>Bayāz</h1>" in client.get("/").text
        assert client.get("/style.css").status_code == 200
        assert client.get("/api/stats").json()["verses"] == 0
