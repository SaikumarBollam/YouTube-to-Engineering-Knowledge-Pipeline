# Architecture

## MVP flow
Browser -> FastAPI -> URL validation -> transcript adapter -> timestamped segments -> optional LLM notes -> JSON response.

The LLM receives transcript text only when note generation is requested and configured. AI output is not independent verification.

## Current boundaries
- No video/audio download or frame extraction.
- No database, background queue, authentication, tenant isolation, rate limits, or quotas.
- Transcript access varies by video, language, region, and runtime environment.
- No automated primary-source citation or claim verification.

## Production direction
Web client -> API/auth/quotas -> job queue -> transcript workers -> optional rights-aware visual analysis -> normalized source records -> primary-documentation retrieval -> note generation and claim checks -> PostgreSQL/object storage -> searchable workspace.

Before public deployment, add secrets management, abuse controls, retention/deletion, audit logs, observability, backups, and security review.
