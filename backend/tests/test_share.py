"""Posting a finished video and exporting it for an editor."""

import io
import zipfile
from contextlib import closing
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient

from app import admin, publish
from app.db import connect
from app.main import app
from app.pipeline.media import VideoInfo
from tests.test_admin import DASHBOARD, fake_worker, renders_as
from tests.test_selection import finish, review, url  # noqa: F401 - fixture


@pytest.fixture
def video(staff: TestClient, review) -> int:  # noqa: F811
    render_id, _ = review
    assert finish(staff, render_id).status_code == 202
    fake_worker(render_chosen=renders_as(b"the video", "my caption")).process_one()
    return render_id


@pytest.fixture
def no_accounts(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_ACCOUNT_ID"):
        monkeypatch.delenv(name, raising=False)
    for name in ("CLIENT_KEY", "CLIENT_SECRET", "REFRESH_TOKEN"):
        monkeypatch.delenv(f"TIKTOK_{name}", raising=False)


def connect_accounts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INSTAGRAM_ACCESS_TOKEN", "ig-token")
    monkeypatch.setenv("INSTAGRAM_ACCOUNT_ID", "ig-account")
    for name in ("CLIENT_KEY", "CLIENT_SECRET", "REFRESH_TOKEN"):
        monkeypatch.setenv(f"TIKTOK_{name}", name.lower())


def fake_platform(monkeypatch: pytest.MonkeyPatch, handler) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        request.read()
        seen.append(request)
        return handler(request)

    real = httpx.Client
    monkeypatch.setattr(
        publish.httpx,
        "Client",
        lambda **kw: real(transport=httpx.MockTransport(answer), **kw),
    )
    return seen


def post(staff: TestClient, render_id: int, platform: str):
    return staff.post(url(render_id, "post"), json={"platform": platform})


def posts(staff: TestClient) -> dict:
    return staff.get(DASHBOARD).json()["videos"][0]["posts"]


def test_posting_needs_a_connected_account(
    staff: TestClient, video: int, no_accounts: None
) -> None:
    assert staff.get(DASHBOARD).json()["posting"] == {
        "instagram": False,
        "tiktok": False,
    }
    assert post(staff, video, "instagram").status_code == 409
    assert posts(staff) == {}


def test_instagram_publishes_a_reel_once(
    staff: TestClient, video: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect_accounts(monkeypatch)

    def instagram(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "rupload.facebook.com":
            assert request.content == b"the video"
            return httpx.Response(200, json={"success": True})
        if path.endswith("/media"):
            assert b"caption=my+caption" in request.content
            return httpx.Response(200, json={"id": "container"})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "reel"})
        if path.endswith("/container"):
            return httpx.Response(200, json={"status_code": "FINISHED"})
        return httpx.Response(200, json={"permalink": "https://instagram.test/reel"})

    fake_platform(monkeypatch, instagram)
    assert post(staff, video, "instagram").status_code == 202
    assert posts(staff)["instagram"] == {
        "status": "done",
        "error": None,
        "url": "https://instagram.test/reel",
    }
    assert post(staff, video, "instagram").status_code == 409


def test_tiktok_gets_the_file_and_a_failure_can_be_retried(
    staff: TestClient, video: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect_accounts(monkeypatch)
    refuse = [True]

    def tiktok(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/token/"):
            return httpx.Response(200, json={"access_token": "a", "refresh_token": "n"})
        if request.url.path.endswith("/init/"):
            if refuse.pop() if refuse else False:
                error = {"code": "spam_risk", "message": "Too many drafts."}
                return httpx.Response(403, json={"error": error})
            data = {"upload_url": "https://upload.tiktok.test/x"}
            return httpx.Response(200, json={"data": data, "error": {"code": "ok"}})
        assert request.headers["Content-Range"] == "bytes 0-8/9"
        return httpx.Response(201)

    seen = fake_platform(monkeypatch, tiktok)
    post(staff, video, "tiktok")
    assert posts(staff)["tiktok"]["error"] == "TikTok refused: Too many drafts."
    post(staff, video, "tiktok")
    assert posts(staff)["tiktok"]["status"] == "done"
    assert seen[-1].content == b"the video"
    # The second time used the refresh token TikTok handed out the first time.
    tokens = [r for r in seen if r.url.path.endswith("/oauth/token/")]
    assert b"refresh_token=n" in tokens[-1].content


def test_export_holds_the_timeline_and_its_media(
    staff: TestClient, video: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    info = VideoInfo(1920, 1080, 30, 60, 0, 0, 1, "", "", "", True)
    monkeypatch.setattr(admin, "video_info", lambda _: info)
    with closing(connect(app.state.db_path)) as conn:
        keys = [r[0] for r in conn.execute("SELECT storage_key FROM clips")]
    for key in keys:
        path: Path = app.state.storage.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"original")

    for target in ("premiere", "davinci"):
        res = staff.get(f"{url(video, 'export')}?target={target}")
        assert res.status_code == 200
        assert f"_{target}.zip" in res.headers["content-disposition"]
        with zipfile.ZipFile(io.BytesIO(res.content)) as package:
            names = package.namelist()
            assert "media/finished.mp4" in names and "README.txt" in names
            xml = next(n for n in names if n.endswith(".xml"))
            root = ET.fromstring(package.read(xml))
            used = {p.text for p in root.iter("pathurl")}
            assert used == {n for n in names if n.startswith("media/")}
        items = root.find("sequence/media/video/track").findall("clipitem")
        # One camera for all three slots of 2 s: one cut of 6 s.
        assert [(i.findtext("start"), i.findtext("end")) for i in items] == [
            ("0", "180")
        ]


def test_export_says_when_footage_is_gone(staff: TestClient, video: int) -> None:
    assert staff.get(f"{url(video, 'export')}?target=premiere").status_code == 409


def test_export_and_posting_need_a_finished_video(
    staff: TestClient,
    review,  # noqa: F811
) -> None:
    render_id, _ = review
    assert staff.get(f"{url(render_id, 'export')}?target=davinci").status_code == 404
    assert post(staff, render_id, "tiktok").status_code == 404
