import pytest

from app.services.youtube import VideoUrlError, parse_collection_url


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.youtube.com/playlist?list=PL1234567890",
            ("playlist", "PL1234567890"),
        ),
        (
            "https://www.youtube.com/channel/UC1234567890123456789012",
            ("channel", "UC1234567890123456789012"),
        ),
        ("https://www.youtube.com/@example-channel", ("handle", "example-channel")),
    ],
)
def test_parse_collection_url(url: str, expected: tuple[str, str]) -> None:
    assert parse_collection_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/playlist?list=PL1234567890",
        "https://www.youtube.com/@",
        "https://www.youtube.com/c/legacy-custom-url",
        "not-a-url",
    ],
)
def test_parse_collection_url_rejects_unsupported_urls(url: str) -> None:
    with pytest.raises(VideoUrlError):
        parse_collection_url(url)
