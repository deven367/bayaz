from contextlib import closing
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bayaz import seed, youtube
from bayaz.app import create_app
from bayaz.db import MIGRATIONS, atomic, connect, database
from bayaz.domain import repository as repo
from bayaz.export import export_jsonl, export_markdown, import_jsonl
from bayaz.search.rank import search

KABIR_URL = youtube.WATCH_URL + seed.KABIR_VIDEO_ID
HINDI_VTT = """WEBVTT

1
00:01:04.492 --> 00:01:13.486 align:start position:0%
<i>कबीरा इस संसार में</i>
तो भाँति भाँति के लोग

2
02:49.926 --> 02:55.000
चदरिया झीनी रे झीनी
"""
ENGLISH_VTT = """WEBVTT

01:04.600 --> 01:13.500
Kabir says, in this world

02:50.000 --> 02:55.100
This cloth &ndash; fine, so fine!
"""


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "api.db", tmp_path / "no-web")) as test_client:
        yield test_client


def test_parse_description_credits():
    credits = youtube.parse_description_credits(
        "Poet: Fana Nizam Kanpuri\nRecital: Fareed Ayaz & Abu Muhammad\n"
        "Lead Vocalist: Alternate credit\nShot on Location at Razi Manzil, Karachi\n"
        "Date: Dec 2016\n"
    )
    assert credits == {
        "poet": "Fana Nizam Kanpuri", "performer": "Fareed Ayaz & Abu Muhammad",
        "translator": None, "location": "Razi Manzil, Karachi", "recorded_date": "Dec 2016",
        "archive_url": None,
    }
    credits = youtube.parse_description_credits(
        "Vocals & Harmonium: Mukhtiyar Ali\nTranslation: Vidya Rao\n"
        "Place of Recording: Bikaner, Rajasthan\nExplore the archive at https://ajabshahar.com.\n"
    )
    assert credits["performer"] == "Mukhtiyar Ali"
    assert credits["translator"] == "Vidya Rao"
    assert credits["location"] == "Bikaner, Rajasthan"
    assert credits["archive_url"] == "https://ajabshahar.com"
    assert youtube.parse_description_credits("Vocals: A")["performer"] == "A"
    assert youtube.parse_description_credits("Lead Vocalist: B")["performer"] == "B"


AJAB_204_CREDITS = """Song Credits:
Lead Vocals & Harmonium: Fariduddin Ayaz & Abu Muhammad
Chorus & Clapping: Ghulam Akram, Ali Akbar
Dholak: Muhammad Ashfa, Muhammad Nawab Kallan

Song Translation: Homayra Ziad
Conversation Translation: Prashant Parvataneni

Place: Sanskriti Kendra, New Delhi, India
Date of Recording: November, 2006
"""


def test_parse_description_credits_reads_ajab_shahar_song_headers():
    credits = youtube.parse_description_credits(
        "Qawwals Fariduddin Ayaz and Abu Mohammed bring together the voices of Baba Zaheen Shah and Kabir.\n"
        "Find lyrics at: http://ajabshahar.com/songs/details/204/Maula-Maula-Laakh-Pukaare-Bhala\n\n"
        + AJAB_204_CREDITS
    )
    assert credits == {
        "poet": None, "performer": "Fariduddin Ayaz & Abu Muhammad", "translator": "Homayra Ziad",
        "location": "Sanskriti Kendra, New Delhi, India", "recorded_date": "November, 2006",
        "archive_url": "http://ajabshahar.com/songs/details/204/Maula-Maula-Laakh-Pukaare-Bhala",
    }
    # The more specific header wins when both appear; the older headers still parse.
    assert youtube.parse_description_credits("Date: 2016\nDate of Recording: 2006")["recorded_date"] == "2006"
    assert youtube.parse_description_credits("Place of Recording: Bikaner")["location"] == "Bikaner"
    assert youtube.parse_description_credits("Lead Vocals: C")["performer"] == "C"


def test_subtitle_tracks_prefer_exact_tags_then_regional_variants():
    vtt = [{"ext": "vtt"}]
    assert youtube.subtitle_tracks({"en-IN": vtt, "hi": vtt}) == {"hi": "hi", "en": "en-IN"}
    assert youtube.subtitle_tracks({"en": vtt, "en-IN": vtt, "ur-PK": vtt}) == {"ur": "ur-PK", "en": "en"}
    assert youtube.subtitle_tracks({"en-US": vtt, "en-GB": vtt, "en-IN": vtt}) == {"en": "en-IN"}
    assert youtube.subtitle_tracks({"en-US": vtt, "en-GB": vtt}) == {"en": "en-GB"}
    # Script variants are transliterations and other formats cannot be parsed.
    assert youtube.subtitle_tracks({"hi-Latn": vtt, "en-IN": [{"ext": "srv3"}], "fr": vtt}) == {}


def test_inspect_video_maps_regional_subtitles_to_base_languages():
    video_id = "Ybayv7RvCXg"
    url = youtube.WATCH_URL + video_id

    def runner(args):
        assert args[-1] == url
        if "--dump-single-json" in args:
            return json.dumps({
                "id": video_id, "title": "Maula Maula", "duration": 2108,
                "description": AJAB_204_CREDITS,
                "subtitles": {"hi": [{"ext": "vtt"}], "en-IN": [{"ext": "vtt"}]},
            })
        assert args[args.index("--sub-langs") + 1] == "hi,en-IN"
        template = args[args.index("--output") + 1]
        for tag, data in (("hi", "WEBVTT\n\n12:03.000 --> 12:08.000\nमस्जिद ढा दे\n"),
                          ("en-IN", "WEBVTT\n\n12:03.000 --> 12:08.000\nDemolish the mosque\n")):
            Path(template.replace(".%(ext)s", f".{tag}.vtt")).write_text(data, encoding="utf-8")
        return ""

    result = youtube.inspect_video(url, runner=runner)
    assert result["subtitle_languages"] == ["hi", "en"]
    assert result["segments"] == [{
        "start_ms": 723000, "end_ms": 728000, "timestamp_label": "12:03",
        "hi": "मस्जिद ढा दे", "ur": None, "en": "Demolish the mosque",
    }]
    assert result["credits"]["performer"] == "Fariduddin Ayaz & Abu Muhammad"
    assert result["credits"]["recorded_date"] == "November, 2006"
    assert result["performer_source"] == "description"


def test_parse_vtt_handles_metadata_entities_and_empty_cues():
    vtt = "\ufeffWEBVTT\n\nNOTE ignored\n00:04.000 --> 00:05.000\nHidden\n\n"
    vtt += "STYLE\n::cue { color: white; }\n\n"
    vtt += "cue-id\n00:01.234 --> 00:03.125 align:start\n<i>A &amp; B</i>\n  &lt;word&gt;\n\n"
    vtt += "00:04.000 --> 00:05.000\n<i> &nbsp; </i>\n\n"
    vtt += "00:06.000 --> 00:05.000\nInvalid timing\n"
    assert youtube.parse_vtt(vtt.replace("\n", "\r\n")) == [
        {"start_ms": 1234, "end_ms": 3125, "timestamp_label": "0:01", "text": "A & B <word>"},
    ]
    assert youtube.parse_vtt(HINDI_VTT)[0] == {
        "start_ms": 64492, "end_ms": 73486, "timestamp_label": "1:04",
        "text": "कबीरा इस संसार में तो भाँति भाँति के लोग",
    }


def test_align_subtitles_groups_overlaps_and_nearby_cues():
    hi = [{"start_ms": 64492, "end_ms": 73486, "text": "कबीरा"},
          {"start_ms": 82000, "end_ms": 84000, "text": "दोहा"}]
    en = [{"start_ms": 85000, "end_ms": 87000, "text": "Couplet"},
          {"start_ms": 65100, "end_ms": 74000, "text": "Kabir"},
          {"start_ms": 91000, "end_ms": 94000, "text": "Next"}]
    ur = [{"start_ms": 64500, "end_ms": 72000, "text": "کبیر"}]
    assert youtube.align_subtitles({"en": en, "ur": ur, "hi": hi}) == [
        {"start_ms": 64492, "end_ms": 74000, "timestamp_label": "1:04", "hi": "कबीरा", "ur": "کبیر", "en": "Kabir"},
        {"start_ms": 82000, "end_ms": 87000, "timestamp_label": "1:22", "hi": "दोहा", "ur": None, "en": "Couplet"},
        {"start_ms": 91000, "end_ms": 94000, "timestamp_label": "1:31", "hi": None, "ur": None, "en": "Next"},
    ]
    assert youtube.align_subtitles({}) == []


def test_inspect_video_downloads_only_manual_selected_vtt():
    calls = []
    outputs = []

    def runner(args):
        calls.append(args)
        assert args[-1] == KABIR_URL
        if "--dump-single-json" in args:
            return json.dumps({
                "id": seed.KABIR_VIDEO_ID, "title": "Chadariya", "channel": "ajab shahar - kabir project",
                "channel_url": "https://www.youtube.com/channel/UC5-91Znw3ZFC4hsX-cHmG_g",
                "duration": 730, "description": "Vocals: Mukhtiyar Ali",
                "subtitles": {lang: [{"ext": "vtt"}] for lang in ("en", "hi", "fr")},
                "automatic_captions": {"ur": [{"ext": "vtt"}]},
            })
        assert "--skip-download" in args
        assert "--write-subs" in args
        assert "--no-write-auto-subs" in args
        assert args[args.index("--sub-langs") + 1] == "hi,en"
        assert args[args.index("--sub-format") + 1] == "vtt"
        template = args[args.index("--output") + 1]
        for lang, data in (("hi", HINDI_VTT), ("en", ENGLISH_VTT)):
            path = Path(template.replace(".%(ext)s", f".{lang}.vtt"))
            path.write_text(data, encoding="utf-8")
            outputs.append(path)
        return ""

    result = youtube.inspect_video(f"https://music.youtube.com/watch?v={seed.KABIR_VIDEO_ID}&list=abc", runner=runner)
    assert result["video_id"] == seed.KABIR_VIDEO_ID
    assert result["url"] == KABIR_URL
    assert result["title"] == "Chadariya"
    assert result["channel"] == "ajab shahar - kabir project"
    assert (result["duration_ms"], result["duration_label"]) == (730000, "12:10")
    assert result["credits"]["performer"] == "Mukhtiyar Ali"
    assert result["performer_source"] == "description"
    assert result["subtitle_groups"][0]["starts_ms"] == [64492]
    assert result["subtitle_languages"] == ["hi", "en"]
    assert result["segments"][0] == {
        "start_ms": 64492, "end_ms": 73500, "timestamp_label": "1:04",
        "hi": "कबीरा इस संसार में तो भाँति भाँति के लोग", "ur": None, "en": "Kabir says, in this world",
    }
    assert result["segments"][1]["en"] == "This cloth – fine, so fine!"
    assert len(calls) == 2
    assert outputs and not any(path.parent.exists() for path in outputs)


def test_inspect_video_with_only_automatic_captions_skips_download():
    def runner(args):
        assert "--dump-single-json" in args
        return json.dumps({"id": "example", "automatic_captions": {"hi": [{"ext": "vtt"}]}})

    result = youtube.inspect_video("https://youtu.be/example?t=64", runner=runner)
    assert result["subtitle_languages"] == []
    assert result["segments"] == []


@pytest.mark.parametrize("path", ["/@ajabshahar", "/@ajabshahar/videos/", "/channel/UCexample"])
def test_fetch_channel_videos_normalizes_url_and_result(path):
    def runner(args):
        assert "--flat-playlist" in args
        assert args[args.index("--playlist-end") + 1] == "2"
        assert args[-1] == "https://www.youtube.com" + path.rstrip("/").removesuffix("/videos") + "/videos"
        return json.dumps({"entries": [
            {"id": "first", "title": "First", "duration": 730.0, "url": "first"},
            None,
            {"id": "second", "title": "Second"},
            {"id": "third", "title": "Third"},
        ]})

    assert youtube.fetch_channel_videos(f"http://youtube.com{path}?feature=shared", 2, runner=runner) == [
        {"video_id": "first", "title": "First", "url": youtube.WATCH_URL + "first",
         "duration_s": 730, "duration_label": "12:10"},
        {"video_id": "second", "title": "Second", "url": youtube.WATCH_URL + "second",
         "duration_s": None, "duration_label": None},
    ]


def test_channels_api_creates_caches_and_refreshes(client, monkeypatch):
    assert client.get("/api/channels").json() == {"items": []}
    payload = {"name": "Test Channel", "url": "https://youtube.com/channel/UCexample/videos",
               "tradition": "Bhakti", "notes": "Manual subtitles"}
    response = client.post("/api/channels", json=payload)
    assert response.status_code == 201
    channel = response.json()
    assert channel == {
        "id": channel["id"], "name": "Test Channel", "url": "https://www.youtube.com/channel/UCexample",
        "channel_id": "UCexample", "tradition": "Bhakti", "notes": "Manual subtitles", "cached_video_count": 0,
    }
    assert client.post("/api/channels", json=payload).status_code == 409
    assert client.post("/api/channels", json=payload | {"url": "https://example.com/channel"}).status_code == 422
    assert client.get("/api/channels/missing/videos").status_code == 404
    assert client.get("/api/channels").json() == {"items": [channel | {
        "total_videos": None, "indexed_videos": 0, "inspected_videos": 0, "transcribed_videos": 0,
        "stored_videos": 0, "stored_verses": 0, "total_duration_s": 0, "last_synced_at": None,
    }]}
    calls = []

    def fetch(url, limit):
        calls.append((url, limit))
        if len(calls) > 2:
            raise youtube.YouTubeError("yt-dlp failed: channel unavailable")
        return [
            {"video_id": video_id, "title": video_id, "url": youtube.WATCH_URL + video_id,
             "duration_s": 90, "duration_label": "1:30"}
            for video_id in (("a", "b") if len(calls) == 1 else ("c",))
        ]

    monkeypatch.setattr(youtube, "fetch_channel_videos", fetch)
    path = f"/api/channels/{channel['id']}/videos"
    response = client.get(path)
    assert response.status_code == 200
    first = response.json()
    assert first["channel"]["cached_video_count"] == 2
    assert [video["video_id"] for video in first["items"]] == ["a", "b"]
    cached = client.get(path, params={"limit": 1}).json()
    assert cached == {"channel": first["channel"], "items": first["items"][:1]}
    updated = client.get(path, params={"refresh": True, "limit": 1}).json()
    assert updated["channel"]["cached_video_count"] == 1
    assert updated["items"][0]["video_id"] == "c"
    assert updated["items"][0]["duration_label"] == "1:30"
    assert calls == [(channel["url"], 50), (channel["url"], 1)]
    failure = client.get(path, params={"refresh": True})
    assert failure.status_code == 502
    assert "channel unavailable" in failure.json()["detail"]
    assert client.get(path).json() == updated


def test_inspect_api_validates_url_and_returns_upstream_errors(client, monkeypatch):
    def runner(args):
        assert args[-1] == KABIR_URL
        return json.dumps({"id": seed.KABIR_VIDEO_ID, "title": "Chadariya"})

    monkeypatch.setattr(youtube, "run_ytdlp", runner)
    path = "/api/youtube/inspect"
    for invalid in ("https://youtube.com.example/watch?v=fake", "ftp://youtu.be/fake",
                    "https://www.youtube.com/@channel", "https://name@youtu.be/fake"):
        assert client.post(path, json={"url": invalid}).status_code == 422
    response = client.post(path, json={"url": KABIR_URL})
    assert response.status_code == 200
    assert response.json()["title"] == "Chadariya"

    def fail(args):
        raise youtube.YouTubeError("yt-dlp failed: unavailable video")

    monkeypatch.setattr(youtube, "run_ytdlp", fail)
    failure = client.post(path, json={"url": KABIR_URL})
    assert failure.status_code == 502
    assert "unavailable video" in failure.json()["detail"]


def test_devanagari_and_urdu_capture_require_only_one_script(client):
    response = client.post("/api/capture", json={"hindi_lines": ["चदरिया झीनी।", "क़लम"], "roman_lines": []})
    assert response.status_code == 201
    verse = response.json()
    assert verse["kind"] == "sher"
    assert verse["readings"][0]["lines"] == [
        {"line_no": 1, "script": "hi", "text": "चदरिया झीनी।"},
        {"line_no": 2, "script": "hi", "text": "क़लम"},
    ]
    for query in ("चदरिया", "क़लम", "क़लम"):
        hit = client.get("/api/search", params={"q": query}).json()["items"][0]
        assert hit["verse"]["id"] == verse["id"]
        assert hit["verse"]["hindi_lines"] == ["चदरिया झीनी।", "क़लम"]
        assert hit["verse"]["roman_lines"] == []
    assert client.get("/api/search", params={"q": "कलम"}).json()["items"] == []

    reading = client.post(f"/api/verses/{verse['id']}/readings", json={
        "hindi_lines": [" ", "कबीरा, इस संसार में।"], "make_preferred": True,
    })
    assert reading.status_code == 200
    hit = client.get("/api/search", params={"q": "कबीरा इस"}).json()["items"][0]
    assert hit["verse"]["hindi_lines"] == ["कबीरा, इस संसार में।"]
    assert hit["match_kind"] == "normalized"
    assert client.post("/api/capture", json={"urdu_lines": ["دیر و حرم"]}).status_code == 201
    assert client.post("/api/capture", json={"roman_lines": [""], "hindi_lines": [" "]}).status_code == 422
    markdown = client.get("/api/export/markdown").text
    assert "## कबीरा, इस संसार में।" in markdown
    assert "> चदरिया झीनी।" in markdown


def test_seed_upgrades_12_verses_and_migrates_existing_search(tmp_path, monkeypatch):
    path = tmp_path / "legacy.db"
    with closing(connect(path)) as old:
        for migration in sorted(MIGRATIONS.glob("00[1-3]_*.sql")):
            old.executescript(migration.read_text(encoding="utf-8"))
        old.execute("PRAGMA user_version = 3")
        with monkeypatch.context() as patch, atomic(old):
            patch.setattr(seed, "MATLA_VIDEO_ID", "BY8oyF1xyCs")
            patch.setattr(seed, "MATLA_VIDEO_TITLE", "Ehl-e Dair-o Haram · private gathering")
            assert seed._load_seed(old) == 12
        # Read the unmigrated schema directly; the repository expects the current columns.
        before = dict(old.execute("""
            SELECT occurrence.id AS occurrence_id, recording_id FROM occurrence
            JOIN recording ON recording.id = recording_id WHERE verse_id = ? AND url = ?
        """, (seed.seed_verse_id(1), seed.LEGACY_MATLA_URL)).fetchone())
        old.execute("INSERT INTO bookmark (id, occurrence_id, anchor_ms, note) VALUES ('kept', ?, 0, 'keep this')",
                    (before["occurrence_id"],))
        reading_id = old.execute(
            "SELECT preferred_reading_id FROM verse WHERE id = ?", (seed.seed_verse_id(2),)
        ).fetchone()[0]
        old.execute("DELETE FROM reading_line WHERE script = 'hi'")  # Legacy seeds had no transliterations.
        old.execute("INSERT INTO reading_line VALUES (?, 1, 'hi', 'क़लम')", (reading_id,))
    with database(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 7
        assert search(conn, "der haram")["items"][0]["verse"]["id"] == seed.seed_verse_id(1)
        assert search(conn, "क़लम")["items"][0]["verse"]["id"] == seed.seed_verse_id(2)
        assert seed.load_seed(conn) == 3 + len(seed.MEHFIL_VERSES)
        assert repo.get_summary(conn, seed.seed_verse_id(2))["hindi_lines"] == ["क़लम"]
        assert search(conn, "दीवाने कम")["items"][0]["verse"]["id"] == seed.seed_verse_id(1)
        assert repo.stats(conn)["verses"] == 15 + len(seed.MEHFIL_VERSES)
        assert {channel["name"] for channel in repo.list_channels(conn)} == {
            "The Dream Journey", "ajab shahar - kabir project",
        }
        matla = repo.get_verse(conn, seed.seed_verse_id(1))
        after = next(item for item in matla["recordings"] if item["occurrence_id"] == before["occurrence_id"])
        assert after["url"] == youtube.WATCH_URL + seed.MATLA_VIDEO_ID
        assert after["recording_id"] == before["recording_id"]
        assert conn.execute("SELECT occurrence_id FROM bookmark WHERE id = 'kept'").fetchone()[0] == after["occurrence_id"]

        razi, doha, chadar = [repo.get_verse(conn, seed.seed_verse_id(index)) for index in (13, 14, 15)]
        assert {lexeme["headword_roman"] for lexeme in razi["lexemes"]} == {"dair", "haram", "deewane", "naqsh-e-qadam"}
        assert razi["claims"][0]["status"] == "traditional"
        assert {item["source_title"] for item in razi["claims"][0]["evidence"]} == {"The Dream Journey", "Sufinama"}
        assert (doha["recordings"][0]["role"], doha["recordings"][0]["start_ms"]) == ("girah", 64492)
        assert (chadar["recordings"][0]["role"], chadar["recordings"][0]["start_ms"]) == ("base", 169926)
        assert search(conn, "कबीरा")["items"][0]["verse"]["id"] == doha["id"]
        assert search(conn, "चदरिया")["items"][0]["verse"]["id"] == chadar["id"]
        snapshot = export_jsonl(conn)
        assert seed.load_seed(conn) == 0
        assert export_jsonl(conn) == snapshot


def test_jsonl_roundtrip_keeps_hindi_and_cached_channel_videos(seeded):
    channel = repo.list_channels(seeded)[0]
    with atomic(seeded):
        repo.replace_channel_videos(seeded, channel["id"], [{
            "video_id": seed.KABIR_VIDEO_ID, "title": "Chadariya", "url": KABIR_URL, "duration_s": 730,
        }])
    portable = export_jsonl(seeded)
    with database(":memory:") as restored:
        counts = import_jsonl(restored, portable)
        assert counts["channel"] == 2
        assert counts["channel_video"] == 1
        assert search(restored, "चदरिया") == search(seeded, "चदरिया")
        assert repo.get_channel(restored, channel["id"])["cached_video_count"] == 1
        assert export_jsonl(restored) == portable
        assert "चदरिया झीनी रे झीनी" in export_markdown(restored)


@pytest.mark.parametrize(("info", "performer", "source"), [
    ({"title": "'Mann Laago Raam Fakiri Ma' sings Padma Ram"}, "Padma Ram", "title"),
    ({"title": "'Maula Maula' & 'Bhala Hua' by Farid Ayaz & Abu Mohammed"}, "Farid Ayaz & Abu Mohammed", "title"),
    ({"title": "'Jauban Dhan' sing Mahesha Ram & Bhage Khan (2009)"}, "Mahesha Ram & Bhage Khan", "title"),
    ({"title": "Song | Poet | Fareed Ayaz & Abu Muhammad Qawwal"}, "Fareed Ayaz & Abu Muhammad Qawwal", "title"),
    ({"title": "Ghazal - Ustad Ameer Ali Khan - DJ2016"}, "Ustad Ameer Ali Khan", "title"),
    ({"title": "Song by Singer @channel | Official Video"}, "Singer", "title"),
    ({"title": "Song by A", "artists": ["B", "C"]}, "B & C", "artist metadata"),
    ({"artist": "A", "description": "Singer – Mukhtiyar Ali\nPoet: Kabir"}, "Mukhtiyar Ali", "description"),
    ({"channel": "Padma Ram - Topic"}, "Padma Ram", "artist channel"),
    ({"description": "Sung by Padma Ram"}, "Padma Ram", "description"),
    ({"description": "स्वर: कबीर मंडली"}, "कबीर मंडली", "description"),
    ({"title": "Poetry by Kabir", "channel": "The Dream Journey", "uploader": "Archive"}, None, None),
])
def test_video_performer_sources(info, performer, source):
    credits, detected = youtube.video_credits(info)
    assert (credits["performer"], detected) == (performer, source)


def test_group_subtitles_keeps_variants_order_and_aligned_text():
    def cue(i, hi=None, ur=None, en=None):
        return {"start_ms": i * 10000, "end_ms": i * 10000 + 2000, "timestamp_label": f"0:{i}0",
                "hi": hi, "ur": ur, "en": en}

    segments = [
        cue(0, "कबीरा इस संसार में..."),
        cue(1, "कबीरा इस संसार में तो भाँति भाँति के लोग।"),
        cue(2, "सबसे हिल मिल चालिए", en="Be kind"),
        cue(3, "कबीरा इस संसार में, तो भाँति भाँति के लोग", en="In this world"),
        cue(4, "सबसे मिल कर चालिए", en="Be kind"),
        cue(5, ur="دیر و حرم"),
        cue(6, ur="دَیر و حرم۔"),
        cue(7, "क़लम"),
        cue(8, "कलम"),
    ]
    groups = youtube.group_subtitles(segments)
    assert [g["indices"] for g in groups] == [[0, 1, 3], [2], [4], [5, 6], [7], [8]]
    assert groups[0]["starts_ms"] == [0, 30000]
    assert groups[0]["hi"] == segments[1]["hi"]
    assert groups[0]["en"] == "In this world"
    assert groups[0]["start_ms"] == 0
    assert segments[1]["en"] is None
    assert youtube.parse_vtt("00:01.000 --> 00:02.000\n&lt;i&gt;कबीर&lt;/i&gt;")[0]["text"] == "कबीर"


def test_add_youtube_selection_is_atomic_and_repeatable(client):
    item = {"url": "https://youtu.be/test?t=60", "title": "A ghazal", "hindi_lines": ["एक।", "दो"],
            "starts_ms": [123456, 60492, 60492], "literal": "One, two", "poet": "Kabir"}
    path = "/api/youtube/add"
    for invalid in ({"url": "https://example.org"}, {"starts_ms": []}, {"starts_ms": [-1]}, {"hindi_lines": []}):
        assert client.post(path, json=item | invalid).status_code == 422
    assert client.get("/api/dashboard").json()["overview"]["verses"] == 0
    saved = client.post(path, json=item).json()
    assert saved["created"]
    stats = client.get("/api/dashboard").json()["overview"]
    assert (stats["performers"], stats["stored_videos"], stats["occurrences"]) == (0, 1, 2)
    detail_url = f"/api/verses/{saved['id']}"
    verse = client.get(detail_url).json()
    assert verse["recordings"][0]["performer"] == "Unknown performer"
    assert verse["readings"][0]["kind"] == "performed"
    assert verse["readings"][0]["source_label"] == "A ghazal"
    assert verse["interpretations"][0]["body"] == "One, two"
    assert verse["claims"][0]["status"] == "suggested"
    assert verse["claims"][0]["evidence"][0]["url"] == youtube.WATCH_URL + "test"
    assert client.get("/api/search", params={"q": "एक"}).json()["items"][0]["verse"]["id"] == saved["id"]
    retry = item | {"url": youtube.WATCH_URL + "test", "hindi_lines": ["एक", "दो"], "performer": "Padma Ram"}
    assert client.post(path, json=retry).json() == {"id": saved["id"], "created": False}
    verse = client.get(detail_url).json()
    assert [(r["title"], r["performer"], r["start_ms"], r["role"]) for r in verse["recordings"]] == [
        ("A ghazal", "Padma Ram", 60492, "base"), ("A ghazal", "Padma Ram", 123456, "repetition")]
    assert client.post(path, json=item | {"hindi_lines": ["दूसरा"]}).json()["created"]
    assert client.post(path, json=item | {"url": "https://youtu.be/other"}).json()["created"]
    stats = client.get("/api/dashboard").json()["overview"]
    assert (stats["verses"], stats["performers"], stats["stored_videos"]) == (3, 1, 2)


def test_manual_youtube_draft_allows_missing_performer_only_for_video(client):
    draft = {"recording_title": "Live", "urdu_lines": ["کبیر"], "timestamp": "0:00.023"}
    for url in ("https://example.org", "https://youtube.com/@channel"):
        assert client.post("/api/capture", json=draft | {"recording_url": url}).status_code == 422
    response = client.post("/api/capture", json=draft | {"recording_url": "https://youtu.be/abc"})
    assert response.status_code == 201
    recording = response.json()["recordings"][0]
    assert (recording["performer"], recording["title"], recording["start_ms"]) == ("Unknown performer", "Live", 23)
