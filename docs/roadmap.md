# Roadmap

## Implemented

- [x] Single-video transcript extraction with timestamps.
- [x] Playlist and channel uploads ingestion through YouTube Data API v3.
- [x] Optional structured engineering notes.
- [x] Per-video error reporting and Markdown collection export.
- [x] SQLite-backed background jobs with progress polling, cooperative cancellation, retry, and restart recovery.
- [x] Skip completed videos when recovering an interrupted job.

## Next priorities

1. Replace the single-process SQLite runner with a shared queue and PostgreSQL job state before multi-instance deployment.
2. Add authentication, authorization, per-user quotas, request limits, and secret-management integration.
3. Add structured observability: job lifecycle events, metrics, traces, redacted logs, and alerting.
4. Add official-documentation retrieval and claim-level evidence links; distinguish transcript claims from independently verified facts.
5. Add intelligent chapter segmentation and topic-level notes with timestamp citations.
6. Add optional frame/slide/code visual extraction where permitted, with provenance and creator-rights safeguards.
7. Add semantic search, deduplication, learning paths, and spaced-repetition review.
8. Add end-to-end integration tests using mocked YouTube and LLM services.
