import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.models import (
    AnalyzeRequest,
    AnalyzeResponse,
    PlaylistAnalyzeRequest,
    PlaylistAnalyzeResponse,
    PlaylistVideoResult,
)
from app.services.notes import generate_notes
from app.services.youtube import (
    PlaylistUnavailable,
    TranscriptUnavailable,
    VideoUrlError,
    extract_video_id,
    fetch_collection_videos,
    fetch_transcript,
)

logger = logging.getLogger(__name__)
settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.2.0")
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(static_dir / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "ai_notes_configured": settings.llm_enabled,
        "youtube_api_configured": bool(settings.youtube_api_key),
    }


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    try:
        video_id = extract_video_id(str(request.url))
        language, segments = await run_in_threadpool(
            fetch_transcript, video_id, request.language
        )
    except VideoUrlError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TranscriptUnavailable as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if sum(len(segment.text) for segment in segments) > settings.max_transcript_chars:
        raise HTTPException(status_code=413, detail="Transcript exceeds configured size limit.")

    notes, warnings, status = None, [], "not_requested"
    if request.generate_notes:
        if not settings.llm_enabled:
            status = "not_configured"
            warnings.append(
                "Captions retrieved. Configure LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL for notes."
            )
        else:
            try:
                notes = await generate_notes(segments, settings)
                status = "generated"
            except Exception as exc:
                status = "failed"
                warnings.append("AI note generation failed; transcript is still available.")
                logger.warning("Note generation failed (%s).", type(exc).__name__)

    return AnalyzeResponse(
        video_id=video_id,
        video_url="https://www.youtube.com/watch?v=" + video_id,
        transcript_language=language,
        transcript=segments,
        notes=notes,
        notes_status=status,
        warnings=warnings,
    )


@app.post("/api/analyze-playlist", response_model=PlaylistAnalyzeResponse)
async def analyze_playlist(request: PlaylistAnalyzeRequest) -> PlaylistAnalyzeResponse:
    try:
        source_type, videos = await run_in_threadpool(
            fetch_collection_videos,
            str(request.url),
            settings.youtube_api_key,
            min(request.max_videos, settings.max_playlist_videos),
            settings.request_timeout_seconds,
        )
    except (VideoUrlError, PlaylistUnavailable) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    results: list[PlaylistVideoResult] = []
    for video in videos:
        video_id = video["video_id"]
        try:
            language, transcript = await run_in_threadpool(
                fetch_transcript, video_id, request.language
            )
            if sum(len(segment.text) for segment in transcript) > settings.max_transcript_chars:
                raise TranscriptUnavailable("Transcript exceeds configured size limit.")
            notes = None
            if request.generate_notes and settings.llm_enabled:
                notes = await generate_notes(transcript, settings)
            results.append(PlaylistVideoResult(
                video_id=video_id,
                title=video["title"],
                video_url=f"https://www.youtube.com/watch?v={video_id}",
                status="processed",
                transcript_language=language,
                transcript=transcript,
                notes=notes,
                warning=(
                    "AI notes are not configured."
                    if request.generate_notes and not settings.llm_enabled else None
                ),
            ))
        except Exception as exc:
            logger.warning("Playlist item %s failed (%s).", video_id, type(exc).__name__)
            results.append(PlaylistVideoResult(
                video_id=video_id,
                title=video["title"],
                video_url=f"https://www.youtube.com/watch?v={video_id}",
                status="failed",
                warning=str(exc) if isinstance(exc, TranscriptUnavailable) else
                    "Processing failed; inspect server logs for details.",
            ))

    return PlaylistAnalyzeResponse(
        source_url=str(request.url),
        source_type=source_type,
        videos_found=len(videos),
        videos_processed=sum(item.status == "processed" for item in results),
        results=results,
        warnings=[
            f"Collection processing is capped at {min(request.max_videos, settings.max_playlist_videos)} videos per request."
        ] if len(videos) >= min(request.max_videos, settings.max_playlist_videos) else [],
    )


@app.post("/api/export/markdown", response_class=PlainTextResponse)
async def export_markdown(result: AnalyzeResponse) -> PlainTextResponse:
    lines = [
        f"# Engineering notes: {result.video_id}",
        "",
        f"Source: {result.video_url}",
        f"Caption language: {result.transcript_language}",
        "",
    ]
    if result.notes:
        lines.extend(["## Summary", result.notes.summary, ""])
        sections = [
            ("Key concepts", result.notes.concepts),
            ("Implementation steps", result.notes.implementation_steps),
            ("Code and commands", result.notes.code_and_commands),
            ("Pitfalls", result.notes.pitfalls),
            ("Version-sensitive items", result.notes.version_sensitive_items),
            ("Follow-up exercises", result.notes.follow_up_exercises),
            ("Needs verification", result.notes.verification_needed),
        ]
        for heading, items in sections:
            if items:
                lines.extend([f"## {heading}", *[f"- {item}" for item in items], ""])
    lines.extend(["## Timestamped transcript", ""])
    for segment in result.transcript:
        seconds = int(segment.start_seconds)
        stamp = f"{seconds // 60:02d}:{seconds % 60:02d}"
        lines.append(f"- [{stamp}]({result.video_url}&t={seconds}s) {segment.text}")
    return PlainTextResponse("\n".join(lines), media_type="text/markdown; charset=utf-8")
