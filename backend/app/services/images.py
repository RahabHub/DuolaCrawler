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
from typing import Optional
from urllib.parse import urlparse

import requests

from app.config import settings

logger = logging.getLogger(__name__)

# 图片本地存储目录
IMAGES_DIR = Path(__file__).parent.parent.parent / "static" / "images"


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
    if not url or not url.startswith("http"):
        return ""

    # 用 URL 的 MD5 作为文件名，避免重复存储
    url_hash = hashlib.md5(url.encode()).hexdigest()
    # 保留原始扩展名
    parsed = urlparse(url)
    ext = os.path.splitext(parsed.path)[1]
    if not ext or len(ext) > 5:
        ext = ".jpg"

    filename = f"{url_hash}{ext}"
    local_path = get_image_dir() / filename

    # 已存在则跳过
    if local_path.exists():
        return str(local_path.relative_to(Path(__file__).parent.parent.parent))

    try:
        resp = requests.get(url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0 (compatible; DuolaCrawler/1.0)",
            "Referer": "https://servicewechat.com/",
        })
        resp.raise_for_status()

        with open(local_path, "wb") as f:
            f.write(resp.content)

        logger.debug(f"图片已下载: {url[:80]} -> {filename}")
        return str(local_path.relative_to(Path(__file__).parent.parent.parent))

    except Exception as e:
        logger.warning(f"图片下载失败 ({url[:80]}...): {e}")
        return ""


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
