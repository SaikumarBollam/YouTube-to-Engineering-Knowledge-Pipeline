import json

from app.config import Settings
from app.models import EngineeringNotes, TranscriptSegment

import httpx


SYSTEM_PROMPT = """You are a rigorous senior engineering educator. Convert a technical-video
transcript into actionable study notes. Use only information supported by the transcript.
Do not invent code, commands, versions, benchmarks, or implementation details. Put uncertain
claims in verification_needed. Distinguish speaker claims from established best practice.
Return valid JSON only, matching the requested keys."""


async def generate_notes(segments: list[TranscriptSegment], settings: Settings) -> EngineeringNotes:
    if not settings.llm_enabled:
        raise RuntimeError("AI notes are not configured.")
    transcript = "\n".join(f"[{s.start_seconds:.1f}s] {s.text}" for s in segments)
    schema = {
        "summary": "string", "concepts": ["string"], "implementation_steps": ["string"],
        "code_and_commands": ["string"], "pitfalls": ["string"],
        "version_sensitive_items": ["string"], "follow_up_exercises": ["string"],
        "verification_needed": ["string"],
    }
    base = settings.llm_base_url.rstrip("/")
    endpoint = base if base.endswith("/chat/completions") else base + "/chat/completions"
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        response = await client.post(
            endpoint,
            headers={"Authorization": "Bearer " + settings.llm_api_key},
            json={"model": settings.llm_model, "temperature": 0.1,
                  "response_format": {"type": "json_object"},
                  "messages": [
                      {"role": "system", "content": SYSTEM_PROMPT},
                      {"role": "user", "content": "Return JSON with this schema: "
                       + json.dumps(schema) + "\n\n" + transcript},
                  ]},
        )
        response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return EngineeringNotes.model_validate_json(content)
