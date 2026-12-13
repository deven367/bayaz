from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

from fastapi.testclient import TestClient

from bayaz import youtube
from bayaz.app import create_app
from bayaz.cli import main
from bayaz.db import MIGRATIONS, atomic, connect, database
from bayaz.domain import repository as repo
from bayaz.export import export_jsonl, import_jsonl


CHANNEL_ID = "UCdashboard"
CHANNEL_URL = f"https://www.youtube.com/channel/{CHANNEL_ID}"
MANUAL_VTT = "WEBVTT\n\n00:00.000 --> 00:02.000\nकबीर\n"


def add_channel(conn):
    return repo.create_channel(conn, "Catalog", CHANNEL_URL, CHANNEL_ID, "Bhakti", "Saved")


def playlist(*entries):
    return json.dumps({"entries": [{"id": video_id, "title": title, "duration": duration}
                                   for video_id, title, duration in entries]})


def test_migration_005_upgrades_existing_database_and_imports_old_jsonl(tmp_path):
    path = tmp_path / "v4.db"
    with closing(connect(path)) as old:
        for migration in sorted(MIGRATIONS.glob("00[1-4]_*.sql")):
            old.executescript(migration.read_text(encoding="utf-8"))
        old.execute("PRAGMA user_version = 4")
        old.execute("INSERT INTO channel (id, name, url) VALUES ('channel', 'Legacy', ?)", (CHANNEL_URL,))
        old.execute("""
            INSERT INTO channel_video (video_id, channel_db_id, title, url, duration_s)
            VALUES ('legacy', 'channel', 'Legacy video', 'https://youtu.be/legacy', 42)
        """)
        entries = [{"table": table, "row": dict(old.execute(f"SELECT * FROM {table}").fetchone())}
                   for table in ("channel", "channel_video")]
    with database(path) as migrated, database(":memory:") as restored:
        assert migrated.execute("PRAGMA user_version").fetchone()[0] == 6
        assert import_jsonl(restored, map(json.dumps, [{"format": "bayaz", "version": 1}, *entries])) == {
            "channel": 1, "channel_video": 1,
        }
        assert export_jsonl(migrated) == export_jsonl(restored)
        stats = repo.dashboard_stats(migrated)
        assert stats["overview"]["total_channel_videos"] == 1
        assert stats["channels"][0]["total_videos"] is None
        assert repo.list_channel_videos(migrated, "channel")[0]["segment_count"] is None
        assert migrated.execute("PRAGMA foreign_key_check").fetchall() == []


def test_sync_fetches_full_catalog_and_preserves_both_inspection_sources(conn):
    channel = add_channel(conn)
    with atomic(conn):
        repo.replace_channel_videos(conn, channel["id"], [
            {"video_id": "indexed", "title": "Old", "url": "https://youtu.be/indexed", "duration_s": None},
        ])
        conn.execute("""
            UPDATE channel_video SET inspected_at = '2000-01-01T00:00:00Z',
                subtitle_languages = 'ur', segment_count = 1 WHERE video_id = 'indexed'
        """)
    repo.record_video_inspection(conn, {
        "video_id": "standalone", "channel_id": CHANNEL_ID, "subtitle_languages": ["hi", "en"],
        "segments": [{}, {}],
    })

    def runner(args):
        assert args == ["--flat-playlist", "--no-warnings", "--dump-single-json", CHANNEL_URL + "/videos"]
        return playlist(("indexed", "Updated", 90), ("standalone", "Standalone", 30),
                        *((f"extra-{i}", f"Extra {i}", None) for i in range(70)))

    synced = repo.sync_channel_catalog(conn, channel["id"], runner=runner)
    assert synced == {
        "id": channel["id"], "name": "Catalog", "url": CHANNEL_URL, "channel_id": CHANNEL_ID, "tradition": "Bhakti",
        "total_videos": 72, "indexed_videos": 72, "inspected_videos": 2, "transcribed_videos": 2,
        "stored_videos": 0, "stored_verses": 0, "total_duration_s": 120, "last_synced_at": synced["last_synced_at"],
    }
    assert datetime.fromisoformat(synced["last_synced_at"]).tzinfo == timezone.utc
    assert len(repo.list_channel_videos(conn, channel["id"])) == 50
    videos = repo.list_channel_videos(conn, channel["id"], limit=2000)
    assert len(videos) == 72
    assert videos[0] == {
        "video_id": "indexed", "title": "Updated", "url": youtube.WATCH_URL + "indexed", "duration_s": 90,
        "duration_label": "1:30", "inspected": True, "transcribed": True, "subtitle_languages": ["ur"],
        "segment_count": 1, "stored_verse_count": 0,
    }
    assert videos[1]["subtitle_languages"] == ["hi", "en"]
    assert videos[1]["segment_count"] == 2
    assert not videos[-1]["transcribed"]
    assert conn.execute("SELECT inspected_at FROM channel_video WHERE video_id = 'indexed'").fetchone()[0] == (
        "2000-01-01T00:00:00Z"
    )


def test_inspection_api_tracks_unindexed_and_cached_videos(tmp_path, monkeypatch):
    path = tmp_path / "inspect.db"
    with database(path) as conn:
        channel = add_channel(conn)
    calls = []

    def runner(args):
        calls.append(args)
        if "--flat-playlist" in args:
            return playlist(("manual", "Subtitle % Video", 65), ("empty", "No subtitles", None))
        video_id = youtube.extract_video_id(args[-1])
        if "--dump-single-json" in args:
            return json.dumps({
                "id": video_id, "channel_url": CHANNEL_URL + "/videos",
                "subtitles": {"hi": [{"ext": "vtt"}]} if video_id == "manual" else {},
                "automatic_captions": {"en": [{"ext": "vtt"}]},
            })
        path = args[args.index("--output") + 1].replace(".%(ext)s", ".hi.vtt")
        Path(path).write_text(MANUAL_VTT, encoding="utf-8")
        return ""

    monkeypatch.setattr(youtube, "run_ytdlp", runner)
    videos_path = f"/api/channels/{channel['id']}/videos"
    with TestClient(create_app(path, tmp_path / "no-web")) as client:
        result = client.post("/api/youtube/inspect", json={"url": "https://youtu.be/manual"})
        assert result.status_code == 200
        assert result.json()["segments"][0]["hi"] == "कबीर"
        before_sync = client.get("/api/dashboard").json()["channels"][0]
        assert (before_sync["indexed_videos"], before_sync["inspected_videos"], before_sync["transcribed_videos"]) == (0, 1, 1)
        synced = client.post(f"/api/channels/{channel['id']}/sync")
        assert synced.status_code == 200
        assert synced.json()["transcribed_videos"] == 1
        empty = client.post("/api/youtube/inspect", json={"url": youtube.WATCH_URL + "empty"})
        assert empty.status_code == 200
        assert empty.json()["subtitle_languages"] == []
        response = client.get(videos_path, params={"q": "SUBTITLE %", "limit": 2000})
        assert response.status_code == 200
        assert [item["video_id"] for item in response.json()["items"]] == ["manual"]
        empty_video = client.get(videos_path, params={"q": "no subtitles"}).json()["items"][0]
        assert empty_video["inspected"] and not empty_video["transcribed"]
        assert empty_video["segment_count"] == 0
        assert client.get(videos_path, params={"q": "missing"}).json()["items"] == []
        assert client.get(videos_path, params={"limit": 2001}).status_code == 422
        assert client.get(videos_path, params={"limit": 0}).status_code == 422
        assert len(calls) == 4
        refreshed = client.get(videos_path, params={"refresh": True, "limit": 1})
        assert refreshed.status_code == 200
        assert refreshed.json()["channel"]["cached_video_count"] == 2
        assert len(refreshed.json()["items"]) == 1
    with database(path) as conn:
        assert conn.execute("SELECT count(*) FROM video_inspection").fetchone()[0] == 2
        assert conn.execute("SELECT count(*) FROM channel_video WHERE inspected_at IS NOT NULL").fetchone()[0] == 2


def test_dashboard_counts_distinct_stored_videos_verses_and_archive_coverage(tmp_path):
    path = tmp_path / "stored.db"
    with database(path) as conn:
        channel = add_channel(conn)
        repo.sync_channel_catalog(conn, channel["id"], runner=lambda _: playlist(
            ("watch", "Watch", 60), ("short", "Short", 90), ("embed", "Embed", 30),
            ("shorts", "Shorts", None), ("external", "External ID", None), ("unused", "Unused", 1),
        ))
        repo.record_video_inspection(conn, {
            "video_id": "not-indexed", "channel_url": CHANNEL_URL, "subtitle_languages": [], "segments": [],
        })
    with TestClient(create_app(path, tmp_path / "no-web")) as client:
        verse = client.post("/api/capture", json={
            "roman_lines": ["First line"], "urdu_lines": ["پہلی سطر"], "poet_name": "Kabir",
            "motifs": ["ishq"], "personal_note": "First reflection", "work_title": "One work",
        }).json()
        other = client.post("/api/capture", json={"hindi_lines": ["दोहा"]}).json()
        assert client.post(f"/api/verses/{verse['id']}/readings", json={"hindi_lines": ["पहली पंक्ति"]}).status_code == 200
        urls = [
            (verse, "https://www.youtube.com/watch?list=x&v=watch&t=3"), (verse, "https://youtu.be/short?t=1"),
            (verse, "https://www.youtube.com/embed/embed?start=2"), (other, "https://youtube.com/shorts/shorts"),
            (verse, "https://example.com/archive"), (other, "https://youtu.be/not-indexed"),
            (verse, "https://youtu.be/short?start=4"), (other, "https://youtu.be/short?start=9"),
            (other, "https://youtu.be/outside"),
        ]
        with database(path) as conn, atomic(conn):
            # Preserve the original URLs as in a legacy import without external IDs.
            for item, url in urls:
                repo.add_occurrence(conn, item["id"], "Singer", "Performance", url, "web",
                                    "external" if url == "https://example.com/archive" else None, 0, "base", None)
            first = conn.execute("SELECT id, performance_id FROM recording LIMIT 1").fetchone()
            conn.execute("""
                INSERT INTO recording (id, performance_id, title, url, provider)
                VALUES ('no-occurrence', ?, 'Unused', 'https://youtu.be/unused', 'youtube')
            """, (first["performance_id"],))
            repo.add_interpretation(conn, verse["id"], "literal", "Meaning", None)
            repo.add_interpretation(conn, verse["id"], "literal", "Another meaning", None)
        for event in ("dil", "dil", "visit"):
            assert client.post(f"/api/verses/{verse['id']}/{event}").status_code == 200
        response = client.get("/api/dashboard")
        assert response.status_code == 200
        dashboard = response.json()
        assert dashboard["overview"] == {
            "verses": 2, "works": 1, "poets": 1, "performers": 1, "motifs": 1, "lexemes": 0,
            "recordings": 10, "occurrences": 9, "reflections": 1, "total_dil": 2,
            "visited_verses": 1, "unvisited_verses": 1, "channels": 1,
            "total_channel_videos": 6, "indexed_channel_videos": 6,
            "inspected_videos": 1, "transcribed_videos": 0, "stored_videos": 7,
        }
        assert dashboard["scripts"] == {"urdu": 1, "hindi": 2, "roman": 1, "multilingual": 1}
        assert dashboard["coverage"] == {
            "with_literal": 1, "with_haqiqi": 0, "with_majazi": 0, "with_personal_note": 1,
            "with_recording": 2, "with_variants": 1, "with_lughat": 0,
        }
        assert {row["status"]: row["count"] for row in dashboard["attribution"]} == {"suggested": 1, "unattributed": 1}
        assert dashboard["top_poets"] == [{"name": "Kabir", "verse_count": 1}]
        assert dashboard["top_motifs"] == [{"slug": "ishq", "label": "ishq", "verse_count": 1}]
        assert dashboard["most_loved"] == [{
            "id": verse["id"], "first_line": "First line", "poet_name": "Kabir", "dil_count": 2, "visits": 1,
        }]
        stats = dashboard["channels"][0]
        assert (stats["stored_videos"], stats["stored_verses"]) == (6, 2)
        assert stats["inspected_videos"] == 1
        video_list = client.get(f"/api/channels/{channel['id']}/videos").json()["items"]
        assert {item["video_id"]: item["stored_verse_count"] for item in video_list} == {
            "watch": 1, "short": 2, "embed": 1, "shorts": 1, "external": 1, "unused": 0,
        }
        assert client.get("/api/channels").json()["items"] == [stats | {"cached_video_count": 6, "notes": "Saved"}]
        assert client.get("/api/stats").json() == {
            key: dashboard["overview"][key] for key in ("verses", "works", "poets", "motifs", "lexemes", "recordings")
        }


def test_channel_sync_routes_report_partial_and_total_errors(tmp_path, monkeypatch):
    path = tmp_path / "sync.db"
    with database(path) as conn:
        channel = add_channel(conn)
        broken = repo.create_channel(conn, "Broken", "https://www.youtube.com/@broken", None, None, None)
    failing_channels = {"@broken"}

    def runner(args):
        assert "--playlist-end" not in args
        if any(channel_path in args[-1] for channel_path in failing_channels):
            raise youtube.YouTubeError("yt-dlp failed: unavailable")
        return playlist(("c", "C", 10)) if "@broken" in args[-1] else playlist(("a", "A", 30), ("b", "B", 60))

    monkeypatch.setattr(youtube, "run_ytdlp", runner)
    with TestClient(create_app(path, tmp_path / "no-web")) as client:
        assert client.post("/api/channels/unknown/sync").status_code == 404
        assert client.post(f"/api/channels/{broken['id']}/sync").status_code == 502
        partial = client.post("/api/channels/sync-all")
        assert partial.status_code == 200
        data = partial.json()
        assert data["sync_errors"] == [{"channel_id": broken["id"], "name": "Broken", "error": "yt-dlp failed: unavailable"}]
        assert data["overview"]["total_channel_videos"] == 2
        assert next(item for item in data["channels"] if item["id"] == channel["id"])["last_synced_at"]
        failing_channels.add(CHANNEL_ID)
        failed = client.post("/api/channels/sync-all")
        assert failed.status_code == 502
        assert failed.json()["overview"] == data["overview"]
        assert {error["channel_id"] for error in failed.json()["sync_errors"]} == {channel["id"], broken["id"]}
        failing_channels.clear()
        success = client.post("/api/channels/sync-all")
        assert success.status_code == 200
        assert success.json() == client.get("/api/dashboard").json()
        assert success.json()["overview"]["total_channel_videos"] == 3


def test_cli_stats_sync_and_youtube_inspection(tmp_path, monkeypatch, capsys):
    path = tmp_path / "cli.db"
    monkeypatch.setenv("BAYAZ_DB_PATH", str(path))
    with database(path) as conn:
        add_channel(conn)

    def runner(args):
        if "--flat-playlist" in args:
            assert "--playlist-end" not in args
            return playlist(("a", "Title", 5), ("b", "Another", 10))
        return json.dumps({"id": "a", "title": "Title", "channel_id": CHANNEL_ID})

    monkeypatch.setattr(youtube, "run_ytdlp", runner)
    assert main(["yt", "https://youtu.be/a"]) == 0
    assert "Manual subtitles: none" in capsys.readouterr().out
    assert main(["sync"]) == 0
    assert "2 2 1 0 0 0" in " ".join(capsys.readouterr().out.split())
    assert main(["stats"]) == 0
    output = capsys.readouterr().out
    assert all(label in output for label in ("Bayāz archive", "Hearts given", "Scripts", "Verse coverage", "Spiritual love", "Catalog"))
    assert "Catalog 2 2 1 0 0 0" in " ".join(output.split())


def test_jsonl_roundtrip_keeps_synced_and_standalone_inspections(conn):
    channel = add_channel(conn)
    repo.sync_channel_catalog(conn, channel["id"], runner=lambda _: playlist(("cached", "Cached", 12)))
    for video_id in ("cached", "standalone"):
        repo.record_video_inspection(conn, {
            "video_id": video_id, "channel_id": CHANNEL_ID, "subtitle_languages": ["ur", "en"],
            "segments": [{}],
        })
    portable = export_jsonl(conn)
    with database(":memory:") as restored:
        assert import_jsonl(restored, portable) == {"channel": 1, "channel_video": 1, "video_inspection": 2}
        assert export_jsonl(restored) == portable
        assert repo.dashboard_stats(restored) == repo.dashboard_stats(conn)
        assert repo.list_channel_videos(restored, channel["id"]) == repo.list_channel_videos(conn, channel["id"])
