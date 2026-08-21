"""
图片下载服务。
下载帖子关联的图片到本地存储，避免外部链接失效。
Author: Rahab
"""

import logging
import os
import hashlib
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests

from app.config import settings

logger = logging.getLogger(__name__)

# 图片本地存储目录
IMAGES_DIR = Path(__file__).parent.parent.parent / "static" / "images"
ALLOWED_IMAGE_HOSTS = {"file.dolacc.com"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/webp": ".webp",
}


def _is_trusted_image_url(url: str) -> bool:
    """仅允许论坛图片域名的 HTTPS 地址，阻断内网和凭证型 URL。"""
    try:
        parsed = urlparse(url)
        return (
            parsed.scheme == "https"
            and (parsed.hostname or "").lower() in ALLOWED_IMAGE_HOSTS
            and parsed.username is None
            and parsed.password is None
            and parsed.port in {None, 443}
        )
    except ValueError:
        return False


def get_image_dir() -> Path:
    """返回图片存储目录 (按日期分子目录)，确保目录存在。"""
    today = datetime.now().strftime("%Y%m%d")
    d = IMAGES_DIR / today
    d.mkdir(parents=True, exist_ok=True)
    return d


def image_url_to_local_path(url: str) -> str:
    """
    将外部图片 URL 下载到本地，返回本地相对路径。
    已存在则跳过下载。
    """
    if not url or not _is_trusted_image_url(url):
        return ""

    url_hash = hashlib.sha256(url.encode()).hexdigest()
    local_dir = get_image_dir()

    try:
        resp = requests.get(url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0 (compatible; DuolaCrawler/1.0)",
            "Referer": "https://servicewechat.com/",
        }, stream=True, allow_redirects=False)
        resp.raise_for_status()
        if not _is_trusted_image_url(resp.url):
            raise ValueError("图片响应地址不可信")
        if 300 <= int(getattr(resp, "status_code", 200)) < 400:
            raise ValueError("图片下载不允许跨地址重定向")
        content_type = resp.headers.get("Content-Type", "").split(";", 1)[0].lower()
        extension = IMAGE_EXTENSIONS.get(content_type)
        if extension is None:
            raise ValueError("响应不是受支持的图片格式")
        content_length = int(resp.headers.get("Content-Length", "0") or 0)
        if content_length > MAX_IMAGE_BYTES:
            raise ValueError("图片超过大小限制")

        filename = f"{url_hash}{extension}"
        local_path = local_dir / filename
        if local_path.exists():
            return str(local_path.relative_to(IMAGES_DIR.parent.parent))
        partial_path = local_path.with_suffix(f"{extension}.partial")
        written = 0
        try:
            with partial_path.open("wb") as stream:
                for chunk in resp.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > MAX_IMAGE_BYTES:
                        raise ValueError("图片超过大小限制")
                    stream.write(chunk)
            if written == 0:
                raise ValueError("图片响应为空")
            os.replace(partial_path, local_path)
        finally:
            partial_path.unlink(missing_ok=True)

        logger.debug("图片已下载: host=%s file=%s", urlparse(url).hostname, filename)
        return str(local_path.relative_to(IMAGES_DIR.parent.parent))

    except Exception as e:
        logger.warning(
            "图片下载失败: host=%s reason=%s",
            urlparse(url).hostname,
            e,
        )
        return ""
    finally:
        if "resp" in locals():
            resp.close()


def download_post_images(images: list[str]) -> list[str]:
    """
    下载帖子中的所有图片，返回本地路径列表。
    失败的图片保留原始 URL 作为备用。
    """
    if not images:
        return []

    local_paths = []
    for url in images:
        local = image_url_to_local_path(url)
        if local:
            local_paths.append(local)
        else:
            local_paths.append(url)  # 下载失败保留原始 URL

    return local_paths
