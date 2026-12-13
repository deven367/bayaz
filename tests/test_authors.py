import json
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from bayaz import authors
from bayaz.app import create_app
from bayaz.capture import CaptureInput, capture
from bayaz.domain import repository as repo


@pytest.fixture(autouse=True)
def empty_index():
    authors.song_index.cache_clear()
    yield
    authors.song_index.cache_clear()


def song(name, body, hindi=None):
    return {"id": 14, "songTitle": {"englishTransliteration": "Two Songs"},
            "poets": [{"name": name, "hindiName": hindi}], "songText": {"original": body}}


def test_medley_uses_section_bylines_and_keeps_evidence_scoped(tmp_path, monkeypatch):
    catalog = [song("First & Second", """
        <h3>पहली रचना</h3><h3>- पहला</h3><p>पहली पंक्ति का रंग</p>
        <h4>यह दूसरी रचना है</h4><h4>- दूसरा</h4><p>यह दूसरी रचना है</p>
    """, "पहला और दूसरा"), song("Multiple Poets", "<p>यह दूसरी रचना है</p>")]
    calls = []

    def fetch(url):
        calls.append(url)
        return json.dumps({"songs": catalog})

    monkeypatch.setattr(authors, "fetch", fetch)
    with TestClient(create_app(tmp_path / "test.db", tmp_path / "no-web")) as client:
        entry = client.post("/api/youtube/add", json={
            "hindi_lines": ["पहली पंक्ति का रंग।", "यह दूसरी रचना है", "अन्य पंक्ति का रंग"],
            "url": "https://youtu.be/example", "title": "Mixed recording", "performer": "Singer", "starts_ms": [0],
        }).json()
        path = "/api/verses/" + entry["id"]
        result = client.post(path + "/authors", json={}).json()
        assert result == client.post(path + "/authors", json={}).json()
        assert calls == ["https://www.ajabshahar.com/api/songs/getPublishedSongs"]
        assert [(m["person_name"], m["line_numbers"]) for m in result["matches"]] == [("First", [1]), ("Second", [2])]
        assert not client.get(path).json()["claims"]
        payload = result["matches"][0] | {"reading_id": result["reading_id"]}
        for invalid in ({"reading_id": "stale"}, {"url": "file:///bad"}, {"line_numbers": [4]}):
            assert client.post(path + "/author-evidence", json=payload | invalid).status_code == 422
        first = client.post(path + "/author-evidence", json=payload).json()
        assert first == client.post(path + "/author-evidence", json=payload).json()
        assert first["relation"] == "excerpt" and first["status"] == "suggested"
        assert first["evidence"][0]["locator"] == "hi · lines 1"
        assert client.get("/api/verses").json()["items"][0]["poet_name"] is None
        assert "selected lines" in client.get("/api/export/markdown").text


def test_archive_search_is_explicit_and_sends_only_selected_line(conn, monkeypatch):
    verse = capture(conn, CaptureInput(roman_lines=["Ahl-e-dair-o-haram rah gae", "This stays private"],
                                       personal_note="private note"))
    calls = []

    def fetch(url):
        calls.append(url)
        if "sufinama" in url:
            raise TimeoutError
        return """
            <div class='genricMatchCard'><a href='/ghazals/test'>ahl-e-dair-o-haram rah ga.e<br/>second line</a>
            <h6>Fana Nizami Kanpuri</h6></div>
            <div class='genricMatchCard'><a href='/poets/other'>ahl-e-dair-o-haram rah gae</a><h6>Other</h6></div>
            <div class='genricMatchCard'><a href='/ghazals/other'>new words rah gae</a><h6>Other</h6></div>
        """

    monkeypatch.setattr(authors, "fetch", fetch)
    for invalid in ({"script": "hi", "line_no": 1}, {"script": "roman", "line_no": 1, "reading_id": "stale"}):
        with pytest.raises(ValueError):
            authors.find_authors(conn, verse["id"], **invalid)
    assert not calls
    found = authors.find_authors(conn, verse["id"], script="roman", line_no=1)
    assert len(calls) == 2
    assert all(parse_qs(urlsplit(url).query) == {"q": ["Ahl-e-dair-o-haram rah gae"], "lang": ["en"]} for url in calls)
    assert found["unavailable"] == ["Sufinama"]
    assert [m["person_name"] for m in found["matches"]] == ["Fana Nizami Kanpuri"]
    assert found["matches"][0]["url"] == "https://www.rekhta.org/ghazals/test"


def test_local_matches_survive_outage_and_preserve_existing_decision(conn, monkeypatch):
    def offline(url):
        raise OSError("offline")

    monkeypatch.setattr(authors, "fetch", offline)
    lines = ["A line shared between readings"]
    for status in ("accepted", "suggested", "disputed", "rejected"):
        capture(conn, CaptureInput(roman_lines=lines, poet_name=status, attribution_status=status,
                                   source_title="Edition", source_url="https://example.org/edition"))
    verse = capture(conn, CaptureInput(roman_lines=lines, poet_name="accepted", attribution_status="accepted",
                                       source_title="Notebook"))
    result = authors.find_authors(conn, verse["id"])
    assert result["unavailable"] == ["Ajab Shahar"]
    assert [m["person_name"] for m in result["matches"]] == ["accepted"]
    match = result["matches"][0]
    match.pop("exact")
    claim = authors.save_evidence(conn, verse["id"], reading_id=result["reading_id"], **match)
    assert claim["id"] == verse["claims"][0]["id"]
    assert claim["status"] == "accepted" and len(claim["evidence"]) == 2
    assert len(repo.get_verse(conn, verse["id"])["claims"]) == 1


def test_close_variants_require_distinct_corroborating_lines(conn, monkeypatch):
    catalog = [song("Poet", "<p>जो सुख पाया गरीबी मां<br>अब मन लागो फकीरी मां</p>")]
    monkeypatch.setattr(authors, "fetch", lambda _: json.dumps({"songs": catalog}))

    def lookup(lines):
        verse = capture(conn, CaptureInput(hindi_lines=lines))
        return authors.find_authors(conn, verse["id"])["matches"]

    first = "जो सुख पायो गरीबी मां"
    assert not lookup([first, first, "जो सुख पाये गरीबी मां"])
    matches = lookup([first, "अब मन लागा फकीरी मां"])
    assert matches[0]["line_numbers"] == [1, 2] and matches[0]["exact"] == 0


@pytest.mark.parametrize("status", ["rejected", "disputed", "accepted"])
def test_saving_evidence_never_overrules_a_decision(conn, status):
    verse = capture(conn, CaptureInput(urdu_lines=["اہلِ دیر و حرم رہ گئے"], poet_name="Poet", attribution_status=status))
    evidence = dict(reading_id=verse["preferred_reading_id"], person_name="Poet", source_title="Archive",
                    url="https://example.org/source", script="ur", line_numbers=[1])
    saved = authors.save_evidence(conn, verse["id"], **evidence)
    assert saved["status"] == status
    assert saved == authors.save_evidence(conn, verse["id"], **(evidence | {"source_title": "Same archive"}))
    assert len(repo.get_verse(conn, verse["id"])["claims"]) == 1
