import base64
import hashlib
import hmac

import httpx
import pytest

from app.replay import recognize
from app.replay.recognize import ACRCloud, RecognizerError


def client(body: dict, seen: list | None = None) -> httpx.Client:
    def answer(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(answer))


def acr(body: dict, seen: list | None = None) -> ACRCloud:
    return ACRCloud(
        "identify-eu-west-1.acrcloud.com", "key", "secret", client(body, seen)
    )


def test_acrcloud_names_the_song() -> None:
    body = {
        "status": {"code": 0, "msg": "Success"},
        "metadata": {
            "music": [{"title": "Neon Streets", "artists": [{"name": "The Midnights"}]}]
        },
    }

    match = acr(body).recognize(b"x" * 2000)

    assert (match.artist, match.title) == ("The Midnights", "Neon Streets")


def test_acrcloud_cover_matches_are_used_when_nothing_exact_matched() -> None:
    song = {"title": "Slow Fire", "artists": [{"name": "The Midnights"}]}
    body = {"status": {"code": 0}, "metadata": {"humming": [song]}}
    exact = {"title": "Other", "artists": [{"name": "Band"}]}

    assert acr(body).recognize(b"x" * 2000).title == "Slow Fire"
    both = {"status": {"code": 0}, "metadata": {"music": [exact], "humming": [song]}}
    assert acr(both).recognize(b"x" * 2000).title == "Other"


def test_acrcloud_the_artist_is_shown_as_the_service_gives_it() -> None:
    body = {
        "status": {"code": 0},
        "metadata": {
            "music": [
                {
                    "title": "Never Gonna Give You Up",
                    "artists": [{"name": "Various Artists"}],
                }
            ]
        },
    }

    match = acr(body).recognize(b"x" * 2000)

    assert (match.artist, match.title) == ("Various Artists", "Never Gonna Give You Up")


def test_acrcloud_a_song_with_no_artist_is_still_a_song() -> None:
    body = {
        "status": {"code": 0},
        "metadata": {"music": [{"title": "Untitled", "artists": []}]},
    }

    match = acr(body).recognize(b"x" * 2000)

    assert (match.artist, match.title) == ("", "Untitled")


def test_acrcloud_signs_the_request_with_the_secret() -> None:
    seen: list[httpx.Request] = []
    acr({"status": {"code": 1001}}, seen).recognize(b"x" * 2000)

    text = seen[0].read().decode("latin-1")
    stamp = text.split('name="timestamp"\r\n\r\n')[1].split("\r\n")[0]
    signature = text.split('name="signature"\r\n\r\n')[1].split("\r\n")[0]
    signed = f"POST\n/v1/identify\nkey\naudio\n1\n{stamp}"
    expected = base64.b64encode(
        hmac.new(b"secret", signed.encode(), hashlib.sha1).digest()
    )
    assert signature == expected.decode()
    assert str(seen[0].url) == "https://identify-eu-west-1.acrcloud.com/v1/identify"


@pytest.mark.parametrize("code", [1001, 2004])
def test_acrcloud_not_knowing_the_song_is_no_match(code: int) -> None:
    assert acr({"status": {"code": code}}).recognize(b"x" * 2000) is None


def test_acrcloud_a_refusal_is_an_error_not_a_miss() -> None:
    with pytest.raises(RecognizerError, match="Invalid"):
        acr({"status": {"code": 3001, "msg": "Invalid access key"}}).recognize(b"x")


def test_recognition_is_off_unless_all_three_acrcloud_settings_are_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SETTOSOCIAL_ACRCLOUD_HOST", "h.example.com")
    monkeypatch.setenv("SETTOSOCIAL_ACRCLOUD_ACCESS_KEY", "k")
    monkeypatch.delenv("SETTOSOCIAL_ACRCLOUD_ACCESS_SECRET", raising=False)
    assert recognize.from_env() is None

    monkeypatch.setenv("SETTOSOCIAL_ACRCLOUD_ACCESS_SECRET", "s")
    assert isinstance(recognize.from_env(), ACRCloud)
