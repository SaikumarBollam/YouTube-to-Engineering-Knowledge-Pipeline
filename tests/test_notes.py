import json

import httpx
import pytest

from app.config import Settings
from app.models import TranscriptSegment
from app.services import notes


VALID_NOTES = {
    "summary": "A concise summary.",
    "concepts": ["queues"],
    "implementation_steps": ["Create a queue"],
    "code_and_commands": [],
    "pitfalls": [],
    "version_sensitive_items": [],
    "follow_up_exercises": [],
    "verification_needed": [],
}


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    @property
    def is_success(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._payload


class FakeClient:
    responses = []
    calls = []

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def post(self, url, headers, json):
        self.calls.append({"url": url, "headers": headers, "json": json})
        return self.responses.pop(0)


@pytest.fixture
def configured_settings():
    return Settings(
        llm_base_url="https://llm.example/v1",
        llm_api_key="test-secret",
        llm_model="test-model",
    )


@pytest.fixture
def transcript():
    return [TranscriptSegment(start_seconds=0, duration_seconds=3, text="Use a queue.")]


@pytest.mark.asyncio
async def test_generates_notes_with_json_mode(monkeypatch, configured_settings, transcript):
    FakeClient.calls = []
    FakeClient.responses = [
        FakeResponse(payload={"choices": [{"message": {"content": json.dumps(VALID_NOTES)}}]})
    ]
    monkeypatch.setattr(notes.httpx, "AsyncClient", FakeClient)

    result = await notes.generate_notes(transcript, configured_settings)

    assert result.summary == "A concise summary."
    assert FakeClient.calls[0]["url"] == "https://llm.example/v1/chat/completions"
    assert FakeClient.calls[0]["json"]["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_retries_without_unsupported_json_mode(
    monkeypatch, configured_settings, transcript
):
    FakeClient.calls = []
    FakeClient.responses = [
        FakeResponse(400, text="response_format json_object is not supported"),
        FakeResponse(payload={"choices": [{"message": {"content": json.dumps(VALID_NOTES)}}]}),
    ]
    monkeypatch.setattr(notes.httpx, "AsyncClient", FakeClient)

    result = await notes.generate_notes(transcript, configured_settings)

    assert result.summary == "A concise summary."
    assert len(FakeClient.calls) == 2
    assert "response_format" not in FakeClient.calls[1]["json"]


@pytest.mark.asyncio
async def test_authentication_error_is_actionable(
    monkeypatch, configured_settings, transcript
):
    FakeClient.responses = [FakeResponse(401)]
    monkeypatch.setattr(notes.httpx, "AsyncClient", FakeClient)

    with pytest.raises(RuntimeError, match="check LLM_API_KEY"):
        await notes.generate_notes(transcript, configured_settings)


@pytest.mark.asyncio
async def test_invalid_model_error_is_actionable(
    monkeypatch, configured_settings, transcript
):
    FakeClient.responses = [FakeResponse(404)]
    monkeypatch.setattr(notes.httpx, "AsyncClient", FakeClient)

    with pytest.raises(RuntimeError, match="check LLM_BASE_URL and LLM_MODEL"):
        await notes.generate_notes(transcript, configured_settings)


@pytest.mark.asyncio
async def test_markdown_fenced_json_is_accepted():
    result = notes._parse_notes("Here are notes:\n```json\n" + json.dumps(VALID_NOTES) + "\n```")
    assert result.summary == "A concise summary."


@pytest.mark.asyncio
async def test_malformed_json_has_clear_error():
    with pytest.raises(RuntimeError, match="not valid engineering-notes JSON"):
        notes._parse_notes("{not json}")


@pytest.mark.asyncio
async def test_empty_transcript_is_rejected(configured_settings):
    with pytest.raises(RuntimeError, match="Transcript is empty"):
        await notes.generate_notes([], configured_settings)
