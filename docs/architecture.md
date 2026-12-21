# Architecture

## Request flow

- FastAPI validates video, playlist, and channel requests.
- YouTube Data API v3 resolves playlist items or a channel's uploads playlist.
- `youtube-transcript-api` retrieves available captions; transcript segments retain source timestamps.
- An optional OpenAI-compatible chat-completions endpoint produces structured notes.
- Markdown export serializes playlist results for offline study.

## Background collection jobs

`POST /api/jobs` stores the validated request in SQLite and schedules a background coroutine. The worker retrieves collection metadata, processes videos sequentially, and persists the result list and progress after each video. `GET /api/jobs/{id}` exposes progress. Cancellation is checked between videos. Retry starts a new attempt from the beginning.

At startup, queued and interrupted running jobs are recovered. Successfully processed video IDs are skipped, while previously failed video IDs are retried. This makes a single-instance restart resumable at video granularity. A video currently being processed when the process stops may be attempted again.

The SQLite store and in-process task scheduler are intentionally single-instance. Deploy with one Uvicorn worker only. This is not a distributed queue and does not provide cross-instance locking, worker leases, or exactly-once execution. Production multi-instance deployment should use a shared queue and PostgreSQL-backed job state.

## Trust boundaries

- User-provided URLs are parsed and restricted to supported YouTube hosts and URL patterns.
- API keys remain server-side environment variables.
- Transcript text is untrusted input to the LLM. The note-generation prompt requires uncertainty to be surfaced, but does not independently verify factual claims.
- Do not send private or sensitive transcripts to an LLM provider without reviewing its data handling terms.

## Current limitations

No video/audio downloading, frame extraction, official-documentation retrieval, claim-level citations, authentication, tenant isolation, quotas, or production observability are implemented.
