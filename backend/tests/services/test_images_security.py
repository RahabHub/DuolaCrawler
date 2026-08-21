"""外部图片下载边界测试。

Author: Rahab
"""

from pathlib import Path

from app.services import images


class FakeImageResponse:
    def __init__(self, content: bytes, *, content_length: int | None = None):
        self._content = content
        self.url = "https://file.dolacc.com/post/example.png"
        self.headers = {"Content-Type": "image/png"}
        if content_length is not None:
            self.headers["Content-Length"] = str(content_length)

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size: int):
        yield self._content

    def close(self):
        return None


def test_image_download_rejects_untrusted_or_insecure_urls(monkeypatch):
    def unexpected_request(*args, **kwargs):
        raise AssertionError("不可信地址不应发起网络请求")

    monkeypatch.setattr(images.requests, "get", unexpected_request)

    assert images.image_url_to_local_path("http://file.dolacc.com/a.png") == ""
    assert images.image_url_to_local_path("https://127.0.0.1/a.png") == ""
    assert images.image_url_to_local_path("https://evil.example/a.png") == ""


def test_image_download_streams_a_bounded_raster_file(tmp_path: Path, monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append(kwargs)
        return FakeImageResponse(b"safe-raster", content_length=11)

    monkeypatch.setattr(images, "IMAGES_DIR", tmp_path)
    monkeypatch.setattr(images.requests, "get", fake_get)

    relative_path = images.image_url_to_local_path(
        "https://file.dolacc.com/post/example.png"
    )

    assert relative_path.endswith(".png")
    assert calls == [{
        "timeout": 15,
        "headers": {
            "User-Agent": "Mozilla/5.0 (compatible; DuolaCrawler/1.0)",
            "Referer": "https://servicewechat.com/",
        },
        "stream": True,
        "allow_redirects": False,
    }]
    assert list(tmp_path.rglob("*.png"))[0].read_bytes() == b"safe-raster"


def test_image_download_rejects_oversized_responses(tmp_path: Path, monkeypatch):
    response = FakeImageResponse(b"x", content_length=10 * 1024 * 1024 + 1)
    monkeypatch.setattr(images, "IMAGES_DIR", tmp_path)
    monkeypatch.setattr(images.requests, "get", lambda *args, **kwargs: response)

    result = images.image_url_to_local_path(
        "https://file.dolacc.com/post/oversized.png"
    )

    assert result == ""
    assert not list(tmp_path.rglob("*.png"))
