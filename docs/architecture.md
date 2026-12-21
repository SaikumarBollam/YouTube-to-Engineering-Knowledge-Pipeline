# Architecture

## Current flow
Browser -> FastAPI -> URL validation -> YouTube Data API collection resolver (playlist/channel) -> bounded video list -> caption adapter -> timestamped transcript -> optional LLM notes -> JSON response.

Single-video Markdown export is rendered from a validated response model. Synchronous network-bound transcript and collection calls are moved to FastAPI's thread pool so they do not block the event loop.

## External services
- YouTube Data API v3: resolves playlist items and channel uploads. Requires `YOUTUBE_API_KEY`; quota and collection visibility apply.
- `youtube-transcript-api`: retrieves available captions; transcript availability and runtime access are not guaranteed.
- Optional OpenAI-compatible LLM endpoint: receives transcript text for structured notes.

## Current boundaries
- Collection processing is synchronous, sequential, and bounded by configuration/request limits.
- No persisted jobs, progress events, retries, cancellation, or resume.
- No video/audio download or frame extraction.
- No database, authentication, tenant isolation, rate limits, or quotas.
- No automated primary-source retrieval or claim-level verification.
- LLM-generated notes are not independently verified.

## Production direction
Web client -> API/auth/quotas -> durable job queue -> transcript workers -> optional rights-aware visual analysis -> normalized source records -> curated primary-documentation retrieval -> note generation and claim checks -> PostgreSQL/object storage -> searchable workspace.

Before public deployment, add secrets management, abuse controls, retention/deletion, audit logs, observability, backups, and security review.
