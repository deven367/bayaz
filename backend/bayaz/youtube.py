from collections.abc import Callable
from html import unescape
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import SplitResult, parse_qs, urlsplit

from .domain import repository

WATCH_URL = "https://www.youtube.com/watch?v="
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
LANGUAGES = ("hi", "ur", "en")
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]+")
CUE_TIME = r"(?:[0-9]{2,}:)?[0-5][0-9]:[0-5][0-9]\.[0-9]{3}"
CUE_TIMING = re.compile(rf"^({CUE_TIME})[ \t]+-->[ \t]+({CUE_TIME})(?:[ \t]+.*)?$")
CREDITS = {
    "poet": ("Poet",),
    "performer": ("Recital", "Vocals & Harmonium", "Vocals", "Lead Vocalist"),
    "translator": ("Translation",),
    "location": ("Shot on Location at", "Place of Recording", "Shot on Location in"),
    "recorded_date": ("Date",),
}
Runner = Callable[[list[str]], str]


class YouTubeError(RuntimeError):
    """A metadata or subtitle request failed."""


def youtube_url(url: str) -> SplitResult:
    parsed = urlsplit(url.strip())
    if (
        parsed.scheme not in {"http", "https"} or parsed.hostname not in HOSTS
        or parsed.username is not None or parsed.port is not None
    ):
        raise ValueError("Enter an HTTP or HTTPS YouTube URL")
    return parsed


def channel_location(url: str) -> tuple[str, str | None]:
    parsed = youtube_url(url)
    path = parsed.path.rstrip("/").removesuffix("/videos")
    if parsed.hostname == "youtu.be" or not re.fullmatch(r"/(?:@[\w.-]+|(?:channel|c|user)/[\w.-]+)", path):
        raise ValueError("Enter a YouTube channel URL such as youtube.com/@handle or youtube.com/channel/ID")
    channel_id = path.split("/")[-1] if path.startswith("/channel/") else None
    return f"https://www.youtube.com{path}", channel_id


def extract_video_id(url: str | None) -> str | None:
    if not url:
        return None
    try:
        parsed = youtube_url(url)
    except ValueError:
        return None
    parts = parsed.path.strip("/").split("/")
    video_id = ""
    if parsed.hostname == "youtu.be":
        if len(parts) == 1:
            video_id = parts[0]
    elif parts == ["watch"]:
        video_id = parse_qs(parsed.query).get("v", [""])[0]
    elif len(parts) == 2 and parts[0] in {"embed", "shorts", "live", "v"}:
        video_id = parts[1]
    return video_id if VIDEO_ID.fullmatch(video_id) else None


def video_location(url: str) -> str:
    if not (video_id := extract_video_id(url)):
        raise ValueError("Enter a URL for an individual YouTube video")
    return WATCH_URL + video_id


def run_ytdlp(args: list[str]) -> str:
    try:
        result = subprocess.run(
            ["yt-dlp", "--ignore-config", *args], capture_output=True, check=True,
            encoding="utf-8", errors="replace", timeout=90,
        )
    except FileNotFoundError as error:
        raise YouTubeError("yt-dlp was not found. Install yt-dlp and ensure it is on PATH.") from error
    except subprocess.TimeoutExpired as error:
        raise YouTubeError("yt-dlp timed out while contacting YouTube. Try again.") from error
    except subprocess.CalledProcessError as error:
        message = (error.stderr or error.stdout or "").strip()
        raise YouTubeError(f"yt-dlp failed: {message or f'exit status {error.returncode}'}") from error
    except OSError as error:
        raise YouTubeError(f"Could not run yt-dlp: {error}") from error
    return result.stdout


def read_metadata(runner: Runner, args: list[str]) -> dict:
    try:
        data = json.loads(runner(args))
    except json.JSONDecodeError as error:
        raise YouTubeError("yt-dlp returned invalid JSON metadata.") from error
    if not isinstance(data, dict):
        raise YouTubeError("yt-dlp returned unexpected YouTube metadata.")
    return data


def parse_description_credits(description: str) -> dict:
    credits = dict.fromkeys(CREDITS)
    for field, labels in CREDITS.items():
        for label in labels:
            separator = r"[ \t]*:[ \t]*" if not label.startswith("Shot on Location") else r"(?:[ \t]*:[ \t]*|[ \t]+)"
            match = re.search(rf"^[ \t]*{re.escape(label)}{separator}([^\n\r]+)", description, re.I | re.M)
            if match and match[1].strip():
                credits[field] = match[1].strip()
                break
    archive = re.search(
        r"(?im)^[ \t]*Archive(?: URL)?[ \t]*:[ \t]*(https?://[^\s<>]+)"
        r"|\b(https?://(?:www\.)?(?:ajabshahar\.com|sufinama\.org)(?:/[^\s<>]*)?)(?=$|[\s<>.,;)\]])",
        description,
    )
    archive_url = (archive[1] or archive[2]) if archive else None
    credits["archive_url"] = archive_url.rstrip(".,;)]") if archive_url else None
    return credits


def cue_ms(value: str) -> int:
    clock, milliseconds = value.split(".")
    seconds = sum(int(part) * 60 ** offset for offset, part in enumerate(reversed(clock.split(":"))))
    return seconds * 1000 + int(milliseconds)


def parse_vtt(vtt_text: str) -> list[dict]:
    cues = []
    blocks = re.split(r"\n[ \t]*\n", vtt_text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff"))
    for block in blocks:
        lines = block.strip().splitlines()
        if not lines or lines[0].split(maxsplit=1)[0] in {"WEBVTT", "NOTE", "STYLE", "REGION"}:
            continue
        timing_index = 0 if "-->" in lines[0] else 1
        if timing_index >= len(lines) or not (timing := CUE_TIMING.fullmatch(lines[timing_index].strip())):
            continue
        start_ms, end_ms = map(cue_ms, timing.groups())
        text = " ".join(unescape(re.sub(r"<[^>]*>", "", " ".join(lines[timing_index + 1:]))).split())
        if text and end_ms >= start_ms:
            cues.append({
                "start_ms": start_ms, "end_ms": end_ms, "timestamp_label": repository.timestamp_label(start_ms),
                "text": unicodedata.normalize("NFC", text),
            })
    return cues


def align_subtitles(tracks: dict[str, list[dict]], tolerance_ms: int = 1500) -> list[dict]:
    cues = sorted(
        ((lang, cue) for lang in LANGUAGES for cue in tracks.get(lang, ())),
        key=lambda item: item[1]["start_ms"],
    )
    used = set()
    segments = []
    for index, (lang, anchor) in enumerate(cues):
        if index in used:
            continue
        start, end = anchor["start_ms"], anchor["end_ms"]
        segment = dict.fromkeys(LANGUAGES)
        segment[lang] = anchor["text"]
        best = {}
        for candidate_index in range(index + 1, len(cues)):
            candidate_lang, cue = cues[candidate_index]
            distance = cue["start_ms"] - end
            if distance > tolerance_ms:
                break
            if candidate_lang == lang or candidate_index in used:
                continue
            overlap = min(end, cue["end_ms"]) - cue["start_ms"]
            score = (-overlap, cue["start_ms"] - start)
            if candidate_lang not in best or score < best[candidate_lang][0]:
                best[candidate_lang] = (score, candidate_index)
        for candidate_lang, (_, candidate_index) in best.items():
            used.add(candidate_index)
            cue = cues[candidate_index][1]
            segment[candidate_lang] = cue["text"]
            end = max(end, cue["end_ms"])
        segments.append({
            "start_ms": start, "end_ms": end, "timestamp_label": repository.timestamp_label(start), **segment,
        })
    return segments


def inspect_video(url: str, *, runner: Runner | None = None) -> dict:
    canonical_url = video_location(url)
    runner = runner or run_ytdlp
    args = ["--skip-download", "--no-warnings", "--no-playlist"]
    info = read_metadata(runner, [*args, "--dump-single-json", canonical_url])
    video_id = info.get("id")
    if not isinstance(video_id, str) or not VIDEO_ID.fullmatch(video_id):
        raise YouTubeError("yt-dlp did not return a YouTube video ID.")
    subtitles = info.get("subtitles") or {}
    languages = [
        lang for lang in LANGUAGES
        if any(track.get("ext", "vtt") == "vtt" for track in subtitles.get(lang, ()))
    ]
    tracks = {}
    if languages:
        try:
            with TemporaryDirectory(prefix="bayaz-subtitles-") as directory:
                output = Path(directory) / "subtitle"
                runner([
                    *args, "--write-subs", "--no-write-auto-subs", "--sub-langs", ",".join(languages),
                    "--sub-format", "vtt", "--output", f"{output}.%(ext)s", canonical_url,
                ])
                for lang in languages:
                    tracks[lang] = parse_vtt(output.with_suffix(f".{lang}.vtt").read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeError) as error:
            raise YouTubeError(f"Could not read the WebVTT subtitles from yt-dlp: {error}") from error
    description = info.get("description") or ""
    duration = info.get("duration")
    duration_ms = round(duration * 1000) if duration is not None else None
    return {
        "video_id": video_id, "url": WATCH_URL + video_id, "title": info.get("title") or video_id,
        "channel": info.get("channel") or info.get("uploader"), "channel_url": info.get("channel_url"),
        "channel_id": info.get("channel_id"),
        "duration_ms": duration_ms, "duration_label": repository.timestamp_label(duration_ms),
        "credits": parse_description_credits(description), "description": description,
        "subtitle_languages": languages, "segments": align_subtitles(tracks),
    }


def video_duration_label(duration_s: int | None) -> str | None:
    return repository.timestamp_label(duration_s * 1000 if duration_s is not None else None)


def fetch_channel_videos(channel_url: str, limit: int | None = 20, *, runner: Runner | None = None) -> list[dict]:
    url, _ = channel_location(channel_url)
    if limit is not None and limit < 1:
        raise ValueError("The video limit must be at least 1")
    args = ["--flat-playlist"]
    if limit is not None:
        args.extend(["--playlist-end", str(limit)])
    data = read_metadata(runner or run_ytdlp, [*args, "--no-warnings", "--dump-single-json", f"{url}/videos"])
    if not isinstance(entries := data.get("entries"), list):
        raise YouTubeError("yt-dlp did not return a YouTube channel video list.")
    videos = []
    seen = set()
    for entry in entries:
        video_id = (entry or {}).get("id")
        if not isinstance(video_id, str) or not VIDEO_ID.fullmatch(video_id) or video_id in seen:
            continue
        seen.add(video_id)
        duration = entry.get("duration")
        duration_s = int(duration) if duration is not None else None
        videos.append({
            "video_id": video_id, "title": entry.get("title") or video_id, "url": WATCH_URL + video_id,
            "duration_s": duration_s, "duration_label": video_duration_label(duration_s),
        })
        if len(videos) == limit:
            break
    return videos
