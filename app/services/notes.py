import asyncio
import json
import re
from typing import Any

import httpx
from pydantic import ValidationError

from app.config import Settings
from app.models import EngineeringNotes, TranscriptSegment


SYSTEM_PROMPT = """You are a rigorous senior engineering educator. Convert a technical-video
transcript into actionable study notes. Use only information supported by the transcript.
Do not invent code, commands, versions, benchmarks, or implementation details. Put uncertain
claims in verification_needed. Distinguish speaker claims from established best practice.
Return valid JSON only, matching the requested keys."""

# Keep each individual request comfortably below common free-tier TPM ceilings.
# 5,000 transcript characters is deliberately conservative because prompt and output
# tokens also count toward provider throughput limits.
CHUNK_CHAR_LIMIT = 5_000
TARGET_TPM = 6_500
MAX_OUTPUT_TOKENS = 1_000
RATE_LIMIT_RETRY_SECONDS = 60


def _endpoint(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if not base:
        raise RuntimeError("LLM_BASE_URL is empty.")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def _extract_content(payload: dict[str, Any]) -> str:
    try:
        content = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(
            "LLM returned an unexpected response shape; expected "
            "choices[0].message.content."
        ) from exc

    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("LLM returned empty note content.")
    return content.strip()


def _parse_notes(content: str) -> EngineeringNotes:
    cleaned = re.sub(r"^\\s*```(?:json)?\\s*|\\s*```\\s*$", "", content, flags=re.I)
    try:
        return EngineeringNotes.model_validate_json(cleaned)
    except ValidationError as exc:
        raise RuntimeError(
            "LLM response was not valid engineering-notes JSON matching the required schema."
        ) from exc


def _is_json_mode_unsupported(response: httpx.Response) -> bool:
    if response.status_code not in (400, 422):
        return False
    message = response.text.lower()
    return any(term in message for term in (
        "response_format", "json_object", "json mode", "structured output",
        "does not support json", "unsupported parameter",
    ))


def _http_error(response: httpx.Response) -> RuntimeError:
    status = response.status_code
    detail = re.sub(r"\\s+", " ", response.text)[:500]
    if status == 413 and "tokens per minute" in detail.lower():
        return RuntimeError(
            "LLM request exceeded the provider's tokens-per-minute limit even after "
            "transcript chunking. Wait for the quota window to reset or reduce "
            "CHUNK_CHAR_LIMIT. Provider detail: " + detail
        )
    messages = {
        401: "LLM authentication failed (HTTP 401); check LLM_API_KEY.",
        403: "LLM provider denied the request (HTTP 403); check account access and model permissions.",
        404: "LLM endpoint or model was not found (HTTP 404); check LLM_BASE_URL and LLM_MODEL.",
        429: "LLM provider rate-limited the request (HTTP 429); retry after the provider's rate limit resets.",
    }
    if status in messages:
        return RuntimeError(messages[status])
    suffix = f" Provider detail: {detail}" if detail else ""
    return RuntimeError(f"LLM provider returned HTTP {status}.{suffix}")


def _transcript_chunks(segments: list[TranscriptSegment]) -> list[str]:
    """Pack timestamped transcript segments into bounded requests without dropping text."""
    chunks: list[str] = []
    current: list[str] = []
    current_size = 0

    for segment in segments:
        line = f"[{segment.start_seconds:.1f}s] {segment.text}"
        # Preserve an unusually long segment by splitting its text into bounded pieces.
        pieces = [line]
        if len(line) > CHUNK_CHAR_LIMIT:
            prefix = f"[{segment.start_seconds:.1f}s] "
            text = segment.text
            pieces = [
                prefix + text[i:i + max(1, CHUNK_CHAR_LIMIT - len(prefix))]
                for i in range(0, len(text), max(1, CHUNK_CHAR_LIMIT - len(prefix)))
            ]

        for piece in pieces:
            extra = len(piece) + (1 if current else 0)
            if current and current_size + extra > CHUNK_CHAR_LIMIT:
                chunks.append("\\n".join(current))
                current, current_size = [], 0
                extra = len(piece)
            current.append(piece)
            current_size += extra

    if current:
        chunks.append("\\n".join(current))
    return chunks


def _merge_notes(notes: list[EngineeringNotes]) -> EngineeringNotes:
    """Merge chunk outputs deterministically; no oversized second LLM call is needed."""
    list_fields = (
        "concepts", "implementation_steps", "code_and_commands", "pitfalls",
        "version_sensitive_items", "follow_up_exercises", "verification_needed",
    )
    merged: dict[str, Any] = {
        "summary": "\\n\\n".join(
            note.summary.strip() for note in notes if note.summary.strip()
        )
    }
    for field in list_fields:
        seen: set[str] = set()
        values: list[str] = []
        for note in notes:
            for value in getattr(note, field):
                normalized = value.strip().casefold()
                if normalized and normalized not in seen:
                    seen.add(normalized)
                    values.append(value)
        merged[field] = values
    return EngineeringNotes.model_validate(merged)


async def _post_completion(
    client: httpx.AsyncClient,
    endpoint: str,
    headers: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, Any]:
    try:
        response = await client.post(endpoint, headers=headers, json=payload)
    except httpx.TimeoutException as exc:
        raise RuntimeError("LLM request timed out; increase REQUEST_TIMEOUT_SECONDS.") from exc
    except httpx.RequestError as exc:
        raise RuntimeError(
            f"Could not connect to the LLM provider ({type(exc).__name__}); "
            "check LLM_BASE_URL and network connectivity."
        ) from exc

    if _is_json_mode_unsupported(response):
        fallback_payload = {
            key: value for key, value in payload.items() if key != "response_format"
        }
        try:
            response = await client.post(
                endpoint, headers=headers, json=fallback_payload
            )
        except httpx.TimeoutException as exc:
            raise RuntimeError("LLM request timed out; increase REQUEST_TIMEOUT_SECONDS.") from exc
        except httpx.RequestError as exc:
            raise RuntimeError(
                f"Could not connect to the LLM provider ({type(exc).__name__})."
            ) from exc

    if not response.is_success:
        raise _http_error(response)
    try:
        result = response.json()
    except ValueError as exc:
        raise RuntimeError("LLM provider returned a non-JSON HTTP response.") from exc
    if not isinstance(result, dict):
        raise RuntimeError("LLM provider returned an unexpected response payload.")
    return result


async def _generate_chunk(
    client: httpx.AsyncClient,
    chunk: str,
    settings: Settings,
    endpoint: str,
    headers: dict[str, str],
) -> EngineeringNotes:
    schema = {
        "summary": "string", "concepts": ["string"], "implementation_steps": ["string"],
        "code_and_commands": ["string"], "pitfalls": ["string"],
        "version_sensitive_items": ["string"], "follow_up_exercises": ["string"],
        "verification_needed": ["string"],
    }
    payload = {
        "model": settings.llm_model,
        "temperature": 0.1,
        "max_tokens": MAX_OUTPUT_TOKENS,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Analyze this transcript section. Return only JSON "
             "with this schema: " + json.dumps(schema) + "\\n\\n" + chunk},
        ],
    }
    result = await _post_completion(client, endpoint, headers, payload)
    return _parse_notes(_extract_content(result))


async def generate_notes(
    segments: list[TranscriptSegment], settings: Settings
) -> EngineeringNotes:
    if not settings.llm_enabled:
        raise RuntimeError(
            "AI notes are not configured; set LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL."
        )
    if not any(segment.text.strip() for segment in segments):
        raise RuntimeError("Transcript is empty; cannot generate AI notes.")

    chunks = _transcript_chunks(segments)
    endpoint = _endpoint(settings.llm_base_url)
    headers = {"Authorization": "Bearer " + settings.llm_api_key}
    timeout = httpx.Timeout(settings.request_timeout_seconds)
    chunk_notes: list[EngineeringNotes] = []

    async with httpx.AsyncClient(timeout=timeout) as client:
        for index, chunk in enumerate(chunks):
            # Sequential calls plus a conservative delay keep aggregate traffic below
            # the common 8k TPM free-tier limit, including generated output tokens.
            started = asyncio.get_running_loop().time()
            chunk_notes.append(
                await _generate_chunk(client, chunk, settings, endpoint, headers)
            )
            if index < len(chunks) - 1:
                estimated_tokens = (len(chunk) + 1_500) / 3.5 + MAX_OUTPUT_TOKENS
                delay = max(0.0, estimated_tokens / TARGET_TPM * 60
                            - (asyncio.get_running_loop().time() - started))
                if delay:
                    await asyncio.sleep(delay)

    return _merge_notes(chunk_notes)
