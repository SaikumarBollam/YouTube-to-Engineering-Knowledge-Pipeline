# Roadmap

## P0 — MVP
- [x] YouTube URL validation.
- [x] Caption retrieval and timestamps.
- [x] Optional structured AI notes.
- [x] Browser interface and URL parser tests.

## P1 — Learning workflow
- [x] Playlist ingestion through YouTube Data API v3.
- [x] Channel uploads ingestion by channel ID or @handle.
- [x] Per-video failure reporting and bounded batch size.
- [x] Markdown export for a single-video result.
- [ ] Playlist-level Markdown/ZIP export.
- [ ] Background jobs with progress, retries, cancellation, and resume.
- [ ] Official documentation retrieval and claim-level citations.
- [ ] Quality rubric and human review.

## P2 — Knowledge system
- [ ] PostgreSQL-backed jobs and notes.
- [ ] Semantic search, deduplication, topic maps, and learning paths.
- [ ] Multi-provider LLM abstraction and cost tracking.
- [ ] Transcript chaptering and source-linked concept maps.

## P3 — Production readiness
- [ ] Authentication, tenant isolation, quotas, and rate limits.
- [ ] Idempotency, retries, and dead-letter handling.
- [ ] Metrics, structured logs, tracing, alerts, and backups.
- [ ] Privacy controls, retention/deletion, and security review.
- [ ] Rights-aware visual analysis after platform and copyright review.
