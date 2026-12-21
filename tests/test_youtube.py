import pytest

from app.services.youtube import VideoUrlError, extract_video_id


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://www.youtube.com/embed/dQw4w9WgXcQ",
    "https://m.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/live/dQw4w9WgXcQ",
])
def test_extract_video_id_accepts_supported_urls(url: str) -> None:
    assert extract_video_id(url) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("url", [
    "https://example.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=short",
    "not-a-url",
    "https://youtu.be/",
])
def test_extract_video_id_rejects_invalid_urls(url: str) -> None:
    with pytest.raises(VideoUrlError):
        extract_video_id(url)
