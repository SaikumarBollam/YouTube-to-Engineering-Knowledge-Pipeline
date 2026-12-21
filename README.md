# YouTube to Engineering Knowledge Pipeline

Turn technical YouTube videos into timestamped engineering study material.

## Current capabilities
- Single-video caption extraction with timestamps.
- Playlist ingestion through the official YouTube Data API.
- Channel uploads ingestion using a channel ID or @handle.
- Optional structured AI notes using an OpenAI-compatible chat-completions endpoint.
- Markdown export for a processed single video.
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

The LLM provider receives transcript text. Review provider privacy, data retention, and processing terms before sending private or sensitive material.

## API
- `GET /api/health`
- `POST /api/analyze`: single video.
- `POST /api/analyze-playlist`: playlist or channel URL, `max_videos` 1–50.
- `POST /api/export/markdown`: accepts an `AnalyzeResponse` JSON body and returns Markdown.

Example collection request:

~~~json
{
  "url": "https://www.youtube.com/playlist?list=PLAYLIST_ID",
  "max_videos": 10,
  "generate_notes": true
}
~~~

## Known limitations
Collection processing is synchronous and capped. Videos without accessible captions are reported individually as failed. There is no persistent job queue, progress stream, resume, or cancellation yet. Channel custom URLs other than channel IDs and @handles are not supported. Transcript availability varies. The application does not download video/audio, inspect frames, or automatically verify claims against official documentation.

This is a learning aid, not a substitute for checking technical claims against primary sources. Respect YouTube's Terms of Service, creator rights, copyright, API quota limits, and LLM provider restrictions. Do not bypass access controls or redistribute content without appropriate rights.

See [architecture](docs/architecture.md) and [roadmap](docs/roadmap.md).
