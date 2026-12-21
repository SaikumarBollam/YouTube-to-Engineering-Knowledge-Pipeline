import asyncio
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
    JobResponse,
    PlaylistAnalyzeRequest,
    PlaylistAnalyzeResponse,
    PlaylistVideoResult,
)
from app.services.jobs import JobStore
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
app = FastAPI(title=settings.app_name, version="0.3.0")
static_dir = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=static_dir), name="static")
job_store = JobStore(settings.job_db_path)
active_tasks: dict[str, asyncio.Task] = {}


def job_response(job: dict) -> JobResponse:
    total = job["videos_found"]
    progress = 100 if job["status"] in {"completed", "partial", "failed", "cancelled"} else (
        int(job["videos_processed"] / total * 100) if total else 0
    )
    return JobResponse(
        job_id=job["job_id"],
        status=job["status"],
        source_url=job["source_url"],
        source_type=job["source_type"],
        videos_found=total,
        videos_processed=job["videos_processed"],
        progress_percent=progress,
        attempt=job["attempt"],
        cancel_requested=job["cancel_requested"],
        error=job["error"],
        created_at=job["created_at"],
        updated_at=job["updated_at"],
        results=[PlaylistVideoResult.model_validate(item) for item in job["results"]],
    )


async def process_video(video: dict, request: PlaylistAnalyzeRequest) -> PlaylistVideoResult:
    video_id = video["video_id"]
    video_url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        language, transcript = await run_in_threadpool(
            fetch_transcript, video_id, request.language
        )
        if sum(len(segment.text) for segment in transcript) > settings.max_transcript_chars:
            raise TranscriptUnavailable("Transcript exceeds configured size limit.")
    except Exception as exc:
        logger.warning("Playlist transcript %s failed (%s).", video_id, type(exc).__name__)
        warning = (
            str(exc) if isinstance(exc, TranscriptUnavailable)
            else "Caption retrieval failed; inspect server logs for details."
        )
        return PlaylistVideoResult(
            video_id=video_id, title=video["title"], video_url=video_url,
            status="failed", warning=warning,
        )

    notes, warning = None, None
    if request.generate_notes:
        if not settings.llm_enabled:
            warning = "AI notes are not configured; transcript was retrieved."
        else:
            try:
                notes = await generate_notes(transcript, settings)
            except Exception as exc:
                warning = "AI note generation failed; transcript was still retrieved."
                logger.warning(
                    "Playlist note generation %s failed (%s).",
                    video_id,
                    type(exc).__name__,
                )

    return PlaylistVideoResult(
        video_id=video_id, title=video["title"], video_url=video_url,
        status="processed", transcript_language=language, transcript=transcript,
        notes=notes, warning=warning,
    )


async def execute_job(job_id: str) -> None:
    job = job_store.get(job_id)
    if not job:
        return
    request = PlaylistAnalyzeRequest.model_validate(job["request"])
    try:
        job_store.update(job_id, status="running", error=None)
        source_type, videos = await run_in_threadpool(
            fetch_collection_videos,
            str(request.url),
            settings.youtube_api_key,
            min(request.max_videos, settings.max_playlist_videos),
            settings.request_timeout_seconds,
        )
        job_store.update(job_id, source_type=source_type, videos_found=len(videos))
        stored = job_store.get(job_id)
        result_by_id = {item["video_id"]: item for item in stored["results"]}
        completed_ids = {
            video_id for video_id, item in result_by_id.items()
            if item["status"] == "processed"
        }
        for video in videos:
            current = job_store.get(job_id)
            if current and current["cancel_requested"]:
                results = list(result_by_id.values())
                job_store.update(
                    job_id, status="cancelled", results_json=results,
                    videos_processed=len(results),
                )
                return
            if video["video_id"] in completed_ids:
                continue
            result = await process_video(video, request)
            result_by_id[video["video_id"]] = result.model_dump(mode="json")
            results = list(result_by_id.values())
            job_store.update(
                job_id, results_json=results, videos_processed=len(results)
            )

        results = list(result_by_id.values())
        failures = sum(item["status"] == "failed" for item in results)
        final_status = "partial" if failures else "completed"
        job_store.update(job_id, status=final_status, results_json=results)
    except (VideoUrlError, PlaylistUnavailable) as exc:
        job_store.update(job_id, status="failed", error=str(exc))
    except Exception as exc:
        logger.exception("Collection job %s failed.", job_id)
        job_store.update(
            job_id, status="failed",
            error=f"Unexpected processing error: {type(exc).__name__}",
        )
    finally:
        active_tasks.pop(job_id, None)


def schedule_job(job_id: str) -> None:
    existing = active_tasks.get(job_id)
    if existing and not existing.done():
        return
    active_tasks[job_id] = asyncio.create_task(execute_job(job_id))


@app.on_event("startup")
async def recover_jobs() -> None:
    for job in job_store.list_recoverable():
        schedule_job(job["job_id"])


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(static_dir / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str | bool]:
    return {
        "status": "ok",
        "ai_notes_configured": settings.llm_enabled,
        "youtube_api_configured": bool(settings.youtube_api_key),
        "persistent_jobs_enabled": True,
    }


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    try:
        video_id = extract_video_id(str(request.url))
        language, segments = await run_in_threadpool(
            fetch_transcript, video_id, request.language
        )
    except (VideoUrlError, TranscriptUnavailable) as exc:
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
        video_url=f"https://www.youtube.com/watch?v={video_id}",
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

    results = []
    for video in videos:
        results.append(await process_video(video, request))
    return PlaylistAnalyzeResponse(
        source_url=str(request.url),
        source_type=source_type,
        videos_found=len(videos),
        videos_processed=len(results),
        results=results,
    )


@app.post("/api/jobs", response_model=JobResponse, status_code=202)
async def create_job(request: PlaylistAnalyzeRequest) -> JobResponse:
    if not settings.youtube_api_key:
        raise HTTPException(
            status_code=503,
            detail="Set YOUTUBE_API_KEY before creating playlist or channel jobs.",
        )
    job = job_store.create(request.model_dump(mode="json"))
    schedule_job(job["job_id"])
    return job_response(job)


@app.get("/api/jobs/{job_id}", response_model=JobResponse)
async def get_job(job_id: str) -> JobResponse:
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job_response(job)


@app.post("/api/jobs/{job_id}/cancel", response_model=JobResponse)
async def cancel_job(job_id: str) -> JobResponse:
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job["status"] in {"completed", "partial", "failed", "cancelled"}:
        return job_response(job)
    if job["status"] == "queued":
        job = job_store.update(job_id, status="cancelled", cancel_requested=True)
    else:
        job = job_store.request_cancel(job_id)
    return job_response(job)


@app.post("/api/jobs/{job_id}/retry", response_model=JobResponse, status_code=202)
async def retry_job(job_id: str) -> JobResponse:
    try:
        job = job_store.retry(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    schedule_job(job_id)
    return job_response(job)


@app.post("/api/export/markdown", response_class=PlainTextResponse)
async def export_markdown(result: PlaylistAnalyzeResponse) -> PlainTextResponse:
    lines = [
        f"# YouTube learning notes: {result.source_type}",
        "",
        f"- Source: {result.source_url}",
        f"- Videos found: {result.videos_found}",
        f"- Results recorded: {result.videos_processed}",
        "",
    ]
    for video in result.results:
        lines.extend([f"## {video.title}", "", f"- Video: {video.video_url}",
                      f"- Status: {video.status}", ""])
        if video.warning:
            lines.extend([f"> Warning: {video.warning}", ""])
        if video.notes:
            notes = video.notes
            lines.extend(["### Summary", "", notes.summary, ""])
            for heading, values in (
                ("Key concepts", notes.concepts),
                ("Implementation steps", notes.implementation_steps),
                ("Code and commands", notes.code_and_commands),
                ("Pitfalls", notes.pitfalls),
                ("Version-sensitive items", notes.version_sensitive_items),
                ("Follow-up exercises", notes.follow_up_exercises),
                ("Needs verification", notes.verification_needed),
            ):
                if values:
                    lines.extend([f"### {heading}", ""])
                    lines.extend(f"- {value}" for value in values)
                    lines.append("")
        if video.transcript:
            lines.extend(["### Timestamped transcript", ""])
            lines.extend(
                f"- [{segment.start_seconds:.1f}s] {segment.text}"
                for segment in video.transcript
            )
            lines.append("")
    return PlainTextResponse("\n".join(lines), media_type="text/markdown")


@app.get("/api/jobs/{job_id}/export/markdown", response_class=PlainTextResponse)
async def export_job_markdown(job_id: str) -> PlainTextResponse:
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job["status"] not in {"completed", "partial", "cancelled"}:
        raise HTTPException(status_code=409, detail="Job is not ready to export.")
    result = PlaylistAnalyzeResponse(
        source_url=job["source_url"],
        source_type=job["source_type"] or "collection",
        videos_found=job["videos_found"],
        videos_processed=job["videos_processed"],
        results=[PlaylistVideoResult.model_validate(item) for item in job["results"]],
    )
    return await export_markdown(result)
