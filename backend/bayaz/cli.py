import argparse
from datetime import date
from pathlib import Path
from sqlite3 import Error as DatabaseError
import sys

from pydantic import ValidationError

from . import youtube
from .capture import CaptureInput, capture
from .config import db_path
from .db import atomic, database
from .domain import repository as repo
from .export import export_markdown, import_jsonl, iter_jsonl
from .resurface import daily_selection
from .search.rank import search
from .seed import load_seed


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(prog="bayaz", description="Bayāz (بیاض), a poetry and listening notebook.")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Initialize the SQLite library")
    commands.add_parser("seed", help="Load the initial collection")
    commands.add_parser("channels", help="List saved YouTube channels")
    commands.add_parser("stats", help="Show archive and channel statistics")
    commands.add_parser("sync", help="Sync the full video catalogs of saved YouTube channels")
    inspect = commands.add_parser("yt", help="Inspect a YouTube video and its manual subtitles")
    inspect.add_argument("url")

    serve = commands.add_parser("serve", help="Run the local web app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8742)

    today = commands.add_parser("today", help="Print today's verse")
    today.add_argument("--date", type=date.fromisoformat)
    today.add_argument("--next", action="store_true", help="Show another verse today")

    find = commands.add_parser("search", help="Search Roman Urdu, Urdu, or Hindi")
    find.add_argument("query")

    add = commands.add_parser("capture", help="Capture a verse interactively or with flags")
    add.add_argument("--roman", action="append", help="Roman line (repeat for each line)")
    add.add_argument("--urdu", action="append", help="Urdu line (repeat for each line)")
    add.add_argument("--hindi", action="append", help="Hindi line (repeat for each line)")
    add.add_argument("--poet")
    add.add_argument("--source")
    add.add_argument("--source-url")
    add.add_argument("--work")
    add.add_argument("--radif")
    add.add_argument("--motif", action="append")
    add.add_argument("--performer")
    add.add_argument("--recording-url")
    add.add_argument("--timestamp")
    add.add_argument("--note")

    export = commands.add_parser("export", help="Write the collection to stdout")
    export.add_argument("--format", choices=("jsonl", "markdown"), default="jsonl")

    ingest = commands.add_parser("import", help="Restore a Bayāz JSONL export")
    ingest.add_argument("file", type=str, help="Path to the export or - for stdin")
    return cli


def capture_input(args: argparse.Namespace) -> CaptureInput:
    roman = args.roman
    urdu = args.urdu
    hindi = args.hindi
    poet = args.poet
    if roman is None and urdu is None and hindi is None:
        roman = []
        print("Enter Roman lines, then a blank line.", file=sys.stderr)
        while line := input().strip():
            roman.append(line)
        if sys.stdin.isatty():
            print("Enter Urdu lines, then a blank line, or skip with Enter.", file=sys.stderr)
            urdu = []
            while line := input().strip():
                urdu.append(line)
        if poet is None and sys.stdin.isatty():
            poet = input("Poet (optional): ").strip() or None

    return CaptureInput(
        roman_lines=roman, urdu_lines=urdu, hindi_lines=hindi, poet_name=poet, source_title=args.source,
        source_url=args.source_url, work_title=args.work, radif=args.radif, personal_note=args.note,
        motifs=args.motif, recording_performer=args.performer, recording_url=args.recording_url,
        timestamp=args.timestamp,
    )


def print_today(pick: dict) -> None:
    verse = pick["verse"]
    if not verse:
        print(pick["reason"])
        return
    reading = next(item for item in verse["readings"] if item["id"] == verse["preferred_reading_id"])
    print(pick["date"])
    for script in ("ur", "hi", "roman"):
        for line in reading["lines"]:
            if line["script"] == script:
                print(line["text"])
    if verse["claims"]:
        print(f"— {verse['claims'][0]['person_name']} ({verse['claims'][0]['status']})")
    print(pick["reason"])


def print_video(video: dict) -> None:
    print(video["title"])
    print(f"Channel: {video['channel'] or 'Unknown'}")
    for key, value in video["credits"].items():
        if value:
            print(f"{key.replace('_', ' ').capitalize()}: {value}")
    print("Manual subtitles: " + (", ".join(video["subtitle_languages"]) or "none"))
    for segment in video["segments"][:10]:
        lines = [f"{lang}: {segment[lang]}" for lang in youtube.LANGUAGES if segment[lang]]
        print(f"[{segment['timestamp_label']}] " + " | ".join(lines))


def print_dashboard(result: dict) -> None:
    overview = result["overview"]
    print("Bayāz archive")
    for label, key in (
        ("Verses", "verses"), ("Works", "works"), ("Poets", "poets"), ("Performers", "performers"),
        ("Motifs", "motifs"), ("Lughat words", "lexemes"), ("Recordings", "recordings"),
        ("Occurrences", "occurrences"), ("Personal reflections", "reflections"), ("Dil hearts", "total_dil"),
        ("Visited verses", "visited_verses"), ("Unvisited verses", "unvisited_verses"),
    ):
        print(f"  {label:<22} {overview[key]:>6,}")
    print("\nScripts")
    for script, count in result["scripts"].items():
        print(f"  {script.capitalize():<22} {count:>6,}")
    print("\nVerse coverage")
    for key, count in result["coverage"].items():
        label = key.removeprefix("with_").replace("_", " ").capitalize()
        print(f"  {label:<22} {count:>6,}")

    channels = result["channels"]
    print("\nYouTube channels")
    if not channels:
        print("  No saved channels.")
        return
    width = max(len(channel["name"]) for channel in channels)
    print(f"  {'Channel':<{width}}  {'Total':>7} {'Indexed':>7} {'Inspected':>9} {'Transcribed':>11} {'Stored':>7} {'Verses':>7}")
    for channel in channels:
        total = channel["total_videos"]
        total_label = f"{total:,}" if total is not None else "—"
        print(f"  {channel['name']:<{width}}  {total_label:>7} {channel['indexed_videos']:>7,} "
              f"{channel['inspected_videos']:>9,} {channel['transcribed_videos']:>11,} "
              f"{channel['stored_videos']:>7,} {channel['stored_verses']:>7,}")


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.command == "serve":
        import uvicorn

        uvicorn.run("bayaz.app:app", host=args.host, port=args.port)
        return 0
    try:
        if args.command == "yt":
            video = youtube.inspect_video(args.url)
            with database() as conn:
                repo.record_video_inspection(conn, video)
            print_video(video)
            return 0
        with database() as conn:
            if args.command == "init":
                print(f"Initialized {db_path()}")
            elif args.command == "seed":
                count = load_seed(conn)
                print(f"Added {count} {'verse' if count == 1 else 'verses'}.")
            elif args.command == "channels":
                for channel in repo.list_channels(conn):
                    print(f"{channel['name']}  {channel['url']}")
            elif args.command == "stats":
                with atomic(conn, write=False):
                    result = repo.dashboard_stats(conn)
                print_dashboard(result)
            elif args.command == "sync":
                result = repo.sync_all_channels(conn)
                print_dashboard(result)
                for error in result.get("sync_errors", ()):
                    print(f"bayaz: {error['name']} — {error['error']}", file=sys.stderr)
                return int(bool(result.get("sync_errors")))
            elif args.command == "today":
                print_today(daily_selection(conn, args.date, advance=args.next))
            elif args.command == "search":
                items = search(conn, args.query)["items"]
                if not items:
                    print("No matches.")
                for item in items:
                    poet = item["verse"]["poet_name"] or "Unattributed"
                    print(f"{item['score']:g} {item['match_kind']}  {item['matched_text']} — {poet}")
            elif args.command == "capture":
                verse = capture(conn, capture_input(args))
                print(f"Captured {verse['id']}")
            elif args.command == "export":
                if args.format == "markdown":
                    sys.stdout.write(export_markdown(conn))
                else:
                    for line in iter_jsonl(conn):
                        sys.stdout.write(line)
            elif args.command == "import":
                if args.file == "-":
                    counts = import_jsonl(conn, sys.stdin)
                else:
                    with Path(args.file).open(encoding="utf-8") as stream:
                        counts = import_jsonl(conn, stream)
                count = counts.get("verse", 0)
                print(f"Restored {count} {'verse' if count == 1 else 'verses'}.")
    except (DatabaseError, EOFError, OSError, ValidationError, ValueError, youtube.YouTubeError) as error:
        print(f"bayaz: {error or 'No verse entered'}", file=sys.stderr)
        return 1
    return 0
