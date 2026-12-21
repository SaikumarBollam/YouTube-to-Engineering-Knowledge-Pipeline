from urllib.parse import parse_qs, urlparse

import httpx
from youtube_transcript_api import YouTubeTranscriptApi

from app.models import TranscriptSegment


class VideoUrlError(ValueError):
    pass


class TranscriptUnavailable(RuntimeError):
    pass


class PlaylistUnavailable(RuntimeError):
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


def parse_collection_url(raw_url: str) -> tuple[str, str]:
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        raise VideoUrlError("Use a YouTube playlist or channel URL.")
    query = parse_qs(parsed.query)
    playlist_id = query.get("list", [""])[0]
    if playlist_id:
        return "playlist", playlist_id

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "channel" and parts[1].startswith("UC"):
        return "channel", parts[1]
    if parts and parts[0].startswith("@") and len(parts[0]) > 1:
        return "handle", parts[0][1:]
    raise VideoUrlError("Supported collection URLs: playlist, /channel/UC… or /@handle.")


def fetch_collection_videos(raw_url: str, api_key: str, limit: int, timeout: float):
    if not api_key:
        raise PlaylistUnavailable("Set YOUTUBE_API_KEY to enable playlist and channel ingestion.")
    kind, identifier = parse_collection_url(raw_url)
    base = "https://www.googleapis.com/youtube/v3"
    params = {"part": "contentDetails", "key": api_key}
    try:
        with httpx.Client(timeout=timeout) as client:
            if kind == "playlist":
                playlist_id = identifier
            else:
                lookup = {"part": "contentDetails", "key": api_key}
                lookup["id" if kind == "channel" else "forHandle"] = identifier
                response = client.get(f"{base}/channels", params=lookup)
                response.raise_for_status()
                channels = response.json().get("items", [])
                if not channels:
                    raise PlaylistUnavailable("YouTube did not return a matching channel.")
                playlist_id = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]

            videos = []
            page_token = None
            while len(videos) < limit:
                request_params = {
                    **params,
                    "playlistId": playlist_id,
                    "maxResults": min(50, limit - len(videos)),
                }
                if page_token:
                    request_params["pageToken"] = page_token
                response = client.get(f"{base}/playlistItems", params=request_params)
                response.raise_for_status()
                payload = response.json()
                for item in payload.get("items", []):
                    details = item.get("snippet", {})
                    video_id = item.get("contentDetails", {}).get("videoId")
                    if video_id:
                        videos.append({
                            "video_id": video_id,
                            "title": details.get("title", "Untitled video"),
                        })
                page_token = payload.get("nextPageToken")
                if not page_token:
                    break
            return kind, videos
    except PlaylistUnavailable:
        raise
    except httpx.HTTPError as exc:
        raise PlaylistUnavailable(
            "YouTube Data API request failed. Check the API key, quota, and collection visibility."
        ) from exc
    except (KeyError, IndexError, TypeError) as exc:
        raise PlaylistUnavailable("YouTube returned an unexpected collection response.") from exc


def fetch_transcript(video_id: str, language: str | None = None):
    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=[language or "en"])
        segments = [
            TranscriptSegment(
                start_seconds=float(item.start),
                duration_seconds=float(item.duration),
                text=str(item.text).strip(),
            )
            for item in fetched
            if str(item.text).strip()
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
