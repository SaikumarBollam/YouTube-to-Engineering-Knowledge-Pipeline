from urllib.parse import parse_qs, urlparse

from youtube_transcript_api import YouTubeTranscriptApi

from app.models import TranscriptSegment


class VideoUrlError(ValueError):
    pass


class TranscriptUnavailable(RuntimeError):
    pass


def extract_video_id(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    video_id = ""

    if host in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.strip("/").split("/")[0]
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith(("/embed/", "/shorts/", "/live/")):
            parts = parsed.path.strip("/").split("/")
            video_id = parts[1] if len(parts) > 1 else ""

    if len(video_id) != 11 or not all(c.isalnum() or c in {"_", "-"} for c in video_id):
        raise VideoUrlError("Provide a valid public YouTube video URL.")
    return video_id


def fetch_transcript(video_id: str, language: str | None = None):
    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=[language or "en"])
        segments = [
            TranscriptSegment(start_seconds=float(item.start), duration_seconds=float(item.duration),
                              text=str(item.text).strip())
            for item in fetched if str(item.text).strip()
        ]
        if not segments:
            raise TranscriptUnavailable("The selected video returned an empty transcript.")
        return str(fetched.language), segments
    except TranscriptUnavailable:
        raise
    except Exception as exc:
        raise TranscriptUnavailable(
            "Captions could not be retrieved. They may be disabled, unavailable "
            "in the requested language, or inaccessible from this environment."
        ) from exc
