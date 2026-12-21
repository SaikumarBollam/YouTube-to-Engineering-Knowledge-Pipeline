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

    # Some OpenAI-compatible providers return text content as typed parts.
    if isinstance(content, list):
        content = "".join(
            part.get("text", "") for part in content if isinstance(part, dict)
        )
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("LLM returned empty note content.")
    return content.strip()


def _parse_notes(content: str) -> EngineeringNotes:
    # Accept common Markdown JSON fences while still validating the complete schema.
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content, flags=re.I)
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
    messages = {
        401: "LLM authentication failed (HTTP 401); check LLM_API_KEY.",
        403: "LLM provider denied the request (HTTP 403); check account access and model permissions.",
        404: "LLM endpoint or model was not found (HTTP 404); check LLM_BASE_URL and LLM_MODEL.",
        429: "LLM provider rate-limited the request (HTTP 429); retry after the provider's rate limit resets.",
    }
    if status in messages:
        return RuntimeError(messages[status])
    # Keep provider diagnostics useful without returning arbitrary response bodies to clients.
    detail = re.sub(r"\s+", " ", response.text)[:240]
    suffix = f" Provider detail: {detail}" if detail else ""
    return RuntimeError(f"LLM provider returned HTTP {status}.{suffix}")


async def generate_notes(
    segments: list[TranscriptSegment], settings: Settings
) -> EngineeringNotes:
    if not settings.llm_enabled:
        raise RuntimeError(
            "AI notes are not configured; set LLM_BASE_URL, LLM_API_KEY, and LLM_MODEL."
        )

    transcript = "\n".join(
        f"[{segment.start_seconds:.1f}s] {segment.text}" for segment in segments
    )
    if not transcript.strip():
        raise RuntimeError("Transcript is empty; cannot generate AI notes.")

    schema = {
        "summary": "string", "concepts": ["string"], "implementation_steps": ["string"],
        "code_and_commands": ["string"], "pitfalls": ["string"],
        "version_sensitive_items": ["string"], "follow_up_exercises": ["string"],
        "verification_needed": ["string"],
    }
    payload = {
        "model": settings.llm_model,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Return JSON with this schema: "
             + json.dumps(schema) + "\n\n" + transcript},
        ],
    }
    headers = {"Authorization": "Bearer " + settings.llm_api_key}
    endpoint = _endpoint(settings.llm_base_url)

    timeout = httpx.Timeout(settings.request_timeout_seconds)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(endpoint, headers=headers, json=payload)
        except httpx.TimeoutException as exc:
            raise RuntimeError(
                f"LLM request timed out after {settings.request_timeout_seconds:g} seconds."
            ) from exc
        except httpx.RequestError as exc:
            raise RuntimeError(
                f"Could not connect to the LLM provider ({type(exc).__name__}); "
                "check LLM_BASE_URL and network connectivity."
            ) from exc

        # JSON mode is not implemented by every otherwise-compatible provider.
        # Retry once without response_format only when the provider explicitly rejects it.
        if _is_json_mode_unsupported(response):
            fallback_payload = {key: value for key, value in payload.items()
                                if key != "response_format"}
            try:
                response = await client.post(
                    endpoint, headers=headers, json=fallback_payload
                )
            except httpx.TimeoutException as exc:
                raise RuntimeError(
                    f"LLM request timed out after {settings.request_timeout_seconds:g} seconds."
                ) from exc
            except httpx.RequestError as exc:
                raise RuntimeError(
                    f"Could not connect to the LLM provider ({type(exc).__name__})."
                ) from exc

        if not response.is_success:
            raise _http_error(response)
        try:
            response_payload = response.json()
        except ValueError as exc:
            raise RuntimeError("LLM provider returned a non-JSON HTTP response.") from exc

    if not isinstance(response_payload, dict):
        raise RuntimeError("LLM provider returned an unexpected response payload.")
    return _parse_notes(_extract_content(response_payload))
