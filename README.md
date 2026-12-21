# YouTube to Engineering Knowledge Pipeline

Turn technical YouTube videos into timestamped engineering notes.

## MVP
- Accept a YouTube video URL.
- Retrieve available captions and preserve timestamps.
- Optionally generate structured engineering notes through an OpenAI-compatible chat-completions API.
- Provide a browser interface and JSON API.

## Run locally
Requires Python 3.11+.

~~~bash
python -m venv .venv
pip install -e ".[dev]"
cp .env.example .env
uvicorn app.main:app --reload
~~~

Open http://127.0.0.1:8000. On Windows, copy .env.example to .env manually.

Set LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL in .env to enable AI notes. The provider receives transcript text; review its privacy and retention terms first.

## API
- GET /api/health
- POST /api/analyze with JSON: {"url":"https://www.youtube.com/watch?v=VIDEO_ID","generate_notes":true}

## Limitations
Transcript availability varies. This MVP does not inspect video frames, download video/audio, verify claims against official documentation, or provide multi-user production features. Verify technical details against primary sources.

Respect YouTube's Terms of Service, creator rights, copyright, and provider restrictions. Do not bypass access controls or redistribute content without appropriate rights.

See docs/architecture.md and docs/roadmap.md.
