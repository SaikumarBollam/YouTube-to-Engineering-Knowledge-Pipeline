# YouTube to Engineering Knowledge Pipeline

Turn technical YouTube videos into timestamped engineering study material.

## Current capabilities

- Single-video caption extraction with timestamps.
- Playlist ingestion through the official YouTube Data API.
- Channel uploads ingestion using a channel ID or @handle.
- Optional structured AI notes using an OpenAI-compatible chat-completions endpoint.
- Persistent collection jobs with live progress polling, cancellation, retry, and restart recovery.
- Per-video failure reporting; completed transcripts remain available when AI note generation fails.
- Markdown export for a processed video collection.
- Browser UI and JSON APIs.

## Run locally

Requires Python 3.11+.

~~~bash
python -m venv .venv
pip install -e ".[dev]"
# Copy .env.example to .env, then configure the keys below.
uvicorn app.main:app --reload
~~~

Open http://127.0.0.1:8000.

### Configuration

- `YOUTUBE_API_KEY`: required for playlist and channel ingestion. Enable YouTube Data API v3 in a Google Cloud project and provide an API key.
- `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`: required for AI-generated notes. The base URL may be an API root or a URL ending in `/chat/completions`.
- `JOB_DB_PATH`: SQLite job database path; defaults to `data/jobs.sqlite3`.

The LLM provider receives transcript text. Review provider privacy, data retention, and processing terms before sending private or sensitive material. `LLM_BASE_URL` should be the provider API root (for example, ending in `/v1`) or the full `/chat/completions` endpoint. The application reports actionable authentication, endpoint/model, rate-limit, timeout, and response-validation errors. If a compatible provider rejects JSON mode, it retries once without the `response_format` parameter and validates the returned JSON locally.



For long videos, AI note generation automatically splits the timestamped transcript into bounded sections (3,000 transcript characters per request), processes sections sequentially with pacing for provider TPM limits, and merges the validated notes without sending the full transcript in one oversized request. This can take longer for long videos on low-throughput/free tiers. The original transcript is returned even if note generation fails. The completion output is capped to control token usage.

## API

- `GET /api/health`
- `POST /api/analyze`: analyze one video.
- `POST /api/analyze-playlist`: synchronous playlist/channel processing (bounded).
- `POST /api/jobs`: enqueue a persistent collection job; returns HTTP 202.
- `GET /api/jobs/{job_id}`: read job state, progress, and accumulated video results.
- `POST /api/jobs/{job_id}/cancel`: request cancellation between videos.
- `POST /api/jobs/{job_id}/retry`: retry a failed, partial, or cancelled job from the beginning.
- `POST /api/export/markdown`: export a playlist response body as Markdown.
- `GET /api/jobs/{job_id}/export/markdown`: export a completed, partial, or cancelled job.

Example job request:

~~~json
{
  "url": "https://www.youtube.com/playlist?list=PLAYLIST_ID",
  "max_videos": 10,
  "generate_notes": true
}
~~~

### Job semantics and limitations

Job metadata and accumulated results are stored in SQLite. Queued and interrupted running jobs are recovered and re-queued at application startup. Progress is available through polling; the current UI polls every 1.2 seconds. Cancellation is cooperative and takes effect between videos. Retry restarts the collection from the beginning rather than resuming only failed videos.

**Run exactly one Uvicorn worker with the SQLite job runner.** This implementation is suitable as a single-instance MVP, not a horizontally scaled production queue. Multiple application workers can race to execute the same job. For production multi-instance deployment, replace the in-process runner with a shared queue/worker system (for example, Redis-backed RQ/Celery or a managed task service), use PostgreSQL for job state, and add leases/heartbeats and idempotency.

## Known limitations

Transcript availability varies. The application does not download video/audio, inspect frames, or automatically verify claims against official documentation. Playlist processing is capped by `MAX_PLAYLIST_VIDEOS`. Channel custom URLs other than channel IDs and @handles are not supported.

This is a learning aid, not a substitute for checking technical claims against primary sources. Respect YouTube's Terms of Service, creator rights, copyright, API quota limits, and LLM provider restrictions. Do not bypass access controls or redistribute content without appropriate rights.

See [architecture](docs/architecture.md) and [roadmap](docs/roadmap.md).
