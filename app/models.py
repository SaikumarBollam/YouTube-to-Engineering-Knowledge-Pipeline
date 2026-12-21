from pydantic import BaseModel, Field, HttpUrl


class AnalyzeRequest(BaseModel):
    url: HttpUrl
    generate_notes: bool = True
    language: str | None = Field(default=None, min_length=2, max_length=20)


class TranscriptSegment(BaseModel):
    start_seconds: float
    duration_seconds: float
    text: str


class EngineeringNotes(BaseModel):
    summary: str
    concepts: list[str]
    implementation_steps: list[str]
    code_and_commands: list[str]
    pitfalls: list[str]
    version_sensitive_items: list[str]
    follow_up_exercises: list[str]
    verification_needed: list[str]


class AnalyzeResponse(BaseModel):
    video_id: str
    video_url: str
    transcript_language: str
    transcript: list[TranscriptSegment]
    notes: EngineeringNotes | None = None
    notes_status: str
    warnings: list[str] = Field(default_factory=list)
