from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class AnalyzeRequest(BaseModel):
    url: HttpUrl
    generate_notes: bool = True
    language: str | None = Field(default=None, min_length=2, max_length=20)


class PlaylistAnalyzeRequest(BaseModel):
    url: HttpUrl
    generate_notes: bool = True
    language: str | None = Field(default=None, min_length=2, max_length=20)
    max_videos: int = Field(default=10, ge=1, le=50)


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


class PlaylistVideoResult(BaseModel):
    video_id: str
    title: str
    video_url: str
    status: str
    transcript_language: str | None = None
    transcript: list[TranscriptSegment] = Field(default_factory=list)
    notes: EngineeringNotes | None = None
    warning: str | None = None


class PlaylistAnalyzeResponse(BaseModel):
    source_url: str
    source_type: str
    videos_found: int
    videos_processed: int
    results: list[PlaylistVideoResult]
    warnings: list[str] = Field(default_factory=list)


class JobResponse(BaseModel):
    job_id: str
    status: Literal["queued", "running", "completed", "partial", "failed", "cancelled"]
    source_url: str
    source_type: str | None = None
    videos_found: int = 0
    videos_processed: int = 0
    progress_percent: int = 0
    attempt: int = 1
    cancel_requested: bool = False
    error: str | None = None
    created_at: datetime
    updated_at: datetime
    results: list[PlaylistVideoResult] = Field(default_factory=list)
