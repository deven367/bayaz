from collections.abc import Iterator
from datetime import date
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import authors, youtube
from .capture import (
    CaptureInput, ClaimInput, CompletionInput, InterpretationInput, InterpretationPatch, MotifInput,
    ReadingInput, RecordingInput, Text, VersePatch, WebURL, WorkPatch, YouTubeAdd, add_claim, add_reading,
    add_recording, add_youtube, capture, complete_verse,
)
from .config import web_dir
from .db import atomic, database
from .domain import repository as repo
from .export import export_jsonl, export_markdown
from .resurface import daily_selection
from .search.rank import search


class YouTubeInput(BaseModel):
    url: str


class AuthorLookup(BaseModel):
    reading_id: str | None = None
    script: str | None = None
    line_no: int | None = None


class AuthorEvidence(BaseModel):
    reading_id: Text
    person_name: Text
    source_title: Text
    url: WebURL
    script: Text
    line_numbers: list[int]


class ChannelInput(YouTubeInput):
    name: Text
    tradition: str | None = None
    notes: str | None = None


def create_app(db_path: str | Path | None = None, static_dir: str | Path | None = None) -> FastAPI:
    api = FastAPI(title="Bayāz (بیاض)", version="0.1.0")

    def connection() -> Iterator[Connection]:
        with database(db_path) as conn:
            yield conn

    Db = Annotated[Connection, Depends(connection)]
    Day = Annotated[date | None, Query(alias="date")]

    @api.exception_handler(repo.NotFound)
    async def not_found(_: Request, error: repo.NotFound):
        return JSONResponse({"detail": str(error)}, status_code=404)

    @api.exception_handler(ValueError)
    async def invalid_value(_: Request, error: ValueError):
        return JSONResponse({"detail": str(error)}, status_code=422)

    @api.exception_handler(youtube.YouTubeError)
    async def youtube_failed(_: Request, error: youtube.YouTubeError):
        return JSONResponse({"detail": str(error)}, status_code=502)

    @api.get("/api/channels")
    def channels(conn: Db):
        with atomic(conn, write=False):
            return {"items": repo.list_channels(conn)}

    @api.post("/api/channels", status_code=201)
    def save_channel(payload: ChannelInput, conn: Db):
        url, channel_id = youtube.channel_location(payload.url)
        with atomic(conn):
            channel = repo.create_channel(conn, payload.name.strip(), url, channel_id, payload.tradition, payload.notes)
            if channel is None:
                raise HTTPException(status_code=409, detail="This YouTube channel is already saved")
            return channel

    @api.post("/api/channels/sync-all")
    def sync_all_channels(conn: Db):
        result = repo.sync_all_channels(conn)
        if result.get("sync_errors") and len(result["sync_errors"]) == result["overview"]["channels"]:
            return JSONResponse(result, status_code=502)
        return result

    @api.post("/api/channels/{channel_id}/sync")
    def sync_channel(channel_id: str, conn: Db):
        return repo.sync_channel_catalog(conn, channel_id)

    @api.get("/api/channels/{id}/videos")
    def channel_videos(
        id: str, conn: Db, refresh: bool = False, limit: Annotated[int, Query(ge=1, le=2000)] = 50, q: str = "",
    ):
        with atomic(conn, write=False):
            channel = repo.get_channel(conn, id)
            if not refresh and (channel["cached_video_count"] or channel["last_synced_at"] is not None):
                return {"channel": channel, "items": repo.list_channel_videos(conn, id, limit, q)}
        fetched = youtube.fetch_channel_videos(channel["url"], limit)
        with atomic(conn):
            if not refresh:
                channel = repo.get_channel(conn, id)
            if refresh or not (channel["cached_video_count"] or channel["last_synced_at"] is not None):
                repo.replace_channel_videos(conn, id, fetched)
                channel = repo.get_channel(conn, id)
            return {"channel": channel, "items": repo.list_channel_videos(conn, id, limit, q)}

    @api.post("/api/youtube/inspect")
    def inspect_youtube_video(payload: YouTubeInput, conn: Db):
        result = youtube.inspect_video(payload.url)
        repo.record_video_inspection(conn, result)
        return result

    @api.post("/api/youtube/add")
    def add_youtube_selection(payload: YouTubeAdd, conn: Db):
        return add_youtube(conn, payload)

    @api.get("/api/today")
    def today(conn: Db, day: Day = None):
        return daily_selection(conn, day)

    @api.post("/api/today/next")
    def next_verse(conn: Db, day: Day = None):
        return daily_selection(conn, day, advance=True)

    @api.get("/api/verses")
    def verses(
        conn: Db, motif: str = "", poet: str = "", work_id: str = "",
        limit: Annotated[int, Query(ge=1)] = 50, offset: Annotated[int, Query(ge=0)] = 0,
    ):
        with atomic(conn, write=False):
            return repo.list_verses(conn, motif=motif, poet=poet, work_id=work_id, limit=limit, offset=offset)

    @api.get("/api/search")
    def find(conn: Db, q: Annotated[str, Query(max_length=500)]):
        with atomic(conn, write=False):
            return search(conn, q)

    @api.get("/api/verses/{verse_id}")
    def verse_detail(verse_id: str, conn: Db) -> repo.VerseDetail:
        with atomic(conn, write=False):
            return repo.get_verse(conn, verse_id)

    @api.post("/api/capture", status_code=201)
    def capture_verse(payload: CaptureInput, conn: Db) -> repo.VerseDetail:
        return capture(conn, payload)

    @api.post("/api/verses/{verse_id}/dil")
    def dil(verse_id: str, conn: Db):
        with atomic(conn):
            repo.record_event(conn, verse_id, "dil")
            return {"dil_count": repo.activity(conn, verse_id)["dil_count"]}

    @api.post("/api/verses/{verse_id}/visit")
    def visit(verse_id: str, conn: Db):
        with atomic(conn):
            repo.record_event(conn, verse_id, "visit")
        return {"ok": True}

    @api.post("/api/verses/{verse_id}/listen")
    def listen(verse_id: str, conn: Db):
        with atomic(conn):
            repo.record_event(conn, verse_id, "listen")
        return {"ok": True}

    @api.post("/api/verses/{verse_id}/interpretations")
    def interpret(verse_id: str, payload: InterpretationInput, conn: Db):
        with atomic(conn):
            repo.record_event(conn, verse_id, "annotate")
            return repo.add_interpretation(conn, verse_id, payload.kind, payload.body, payload.author)

    @api.post("/api/verses/{verse_id}/readings")
    def reading(verse_id: str, payload: ReadingInput, conn: Db):
        with atomic(conn):
            repo.require_verse(conn, verse_id)
            return add_reading(conn, verse_id, payload)

    @api.post("/api/verses/{verse_id}/recordings")
    def recording(verse_id: str, payload: RecordingInput, conn: Db):
        with atomic(conn):
            return add_recording(conn, verse_id, payload)

    @api.post("/api/verses/{verse_id}/claims")
    def claim(verse_id: str, payload: ClaimInput, conn: Db):
        with atomic(conn):
            repo.require_verse(conn, verse_id)
            return add_claim(conn, verse_id, payload)

    @api.post("/api/verses/{verse_id}/authors")
    def find_authors(verse_id: str, payload: AuthorLookup, conn: Db):
        return authors.find_authors(conn, verse_id, **payload.model_dump())

    @api.post("/api/verses/{verse_id}/author-evidence")
    def save_author_evidence(verse_id: str, payload: AuthorEvidence, conn: Db):
        with atomic(conn):
            return authors.save_evidence(conn, verse_id, **payload.model_dump())

    @api.patch("/api/verses/{verse_id}")
    def edit_verse(verse_id: str, payload: VersePatch, conn: Db) -> repo.VerseDetail:
        with atomic(conn):
            return repo.update_verse(conn, verse_id, payload.model_dump(exclude_unset=True))

    @api.post("/api/verses/{verse_id}/complete")
    def complete(verse_id: str, payload: CompletionInput, conn: Db) -> repo.VerseDetail:
        with atomic(conn):
            return complete_verse(conn, verse_id, payload)

    @api.post("/api/verses/{verse_id}/motifs")
    def add_motif(verse_id: str, payload: MotifInput, conn: Db):
        with atomic(conn):
            return {"verse_id": verse_id, "motifs": repo.add_verse_motif(conn, verse_id, payload.label)}

    @api.delete("/api/verses/{verse_id}/motifs/{slug}")
    def remove_motif(verse_id: str, slug: str, conn: Db):
        with atomic(conn):
            repo.remove_verse_motif(conn, verse_id, slug)
        return {"ok": True}

    @api.patch("/api/interpretations/{interpretation_id}")
    def edit_interpretation(interpretation_id: str, payload: InterpretationPatch, conn: Db):
        with atomic(conn):
            return repo.update_interpretation(conn, interpretation_id, payload.model_dump(exclude_unset=True))

    @api.delete("/api/interpretations/{interpretation_id}")
    def delete_interpretation(interpretation_id: str, conn: Db):
        with atomic(conn):
            repo.delete_interpretation(conn, interpretation_id)
        return {"ok": True}

    @api.get("/api/works")
    def works(conn: Db):
        with atomic(conn, write=False):
            return {"items": repo.list_works(conn)}

    @api.get("/api/works/{work_id}")
    def work_detail(work_id: str, conn: Db):
        with atomic(conn, write=False):
            return repo.get_work(conn, work_id)

    @api.patch("/api/works/{work_id}")
    def edit_work(work_id: str, payload: WorkPatch, conn: Db):
        with atomic(conn):
            return repo.update_work(conn, work_id, payload.model_dump(exclude_unset=True))

    @api.get("/api/recordings")
    def recordings(conn: Db):
        with atomic(conn, write=False):
            return {"items": repo.list_recordings(conn)}

    @api.get("/api/recordings/{recording_id}")
    def recording_detail(recording_id: str, conn: Db):
        with atomic(conn, write=False):
            return repo.get_recording(conn, recording_id)

    @api.get("/api/people/{person_id}")
    def person_detail(person_id: str, conn: Db):
        with atomic(conn, write=False):
            return repo.get_person(conn, person_id)

    @api.get("/api/lughat/{lexeme_id}")
    def lexeme_detail(lexeme_id: str, conn: Db):
        with atomic(conn, write=False):
            return repo.get_lexeme(conn, lexeme_id)

    @api.get("/api/motifs")
    def motifs(conn: Db):
        return {"items": repo.list_motifs(conn)}

    @api.get("/api/poets")
    def poets(conn: Db):
        return {"items": repo.list_poets(conn)}

    @api.get("/api/lughat")
    def lughat(conn: Db):
        with atomic(conn, write=False):
            return {"items": repo.list_lexemes(conn)}

    @api.get("/api/export/jsonl")
    def jsonl(conn: Db):
        return PlainTextResponse(export_jsonl(conn), media_type="application/x-ndjson")

    @api.get("/api/export/markdown")
    def markdown(conn: Db):
        return PlainTextResponse(export_markdown(conn), media_type="text/markdown")

    @api.get("/api/stats")
    def stats(conn: Db):
        return repo.stats(conn)

    @api.get("/api/dashboard")
    def dashboard(conn: Db):
        with atomic(conn, write=False):
            return repo.dashboard_stats(conn)

    class RevalidatingStaticFiles(StaticFiles):
        async def get_response(self, path: str, scope):
            response = await super().get_response(path, scope)
            if response.status_code in (200, 304) and (path in ("", ".") or path.endswith((".html", ".js", ".css"))):
                response.headers["Cache-Control"] = "no-cache"
            return response

    directory = Path(static_dir) if static_dir is not None else web_dir()
    if directory.is_dir():
        api.mount("/", RevalidatingStaticFiles(directory=directory, html=True), name="web")
    else:
        @api.get("/", include_in_schema=False)
        def health():
            return {"status": "ok", "service": "bayaz"}

    return api


app = create_app()
