"""系统登录凭证生成与摘要。

登录凭证具有足够随机性，数据库只保存固定长度摘要，避免数据库或管理接口
泄露后可直接冒用用户身份。

Author: Rahab
"""

import hashlib
import secrets


def generate_token() -> str:
    """生成只向用户展示一次的高熵登录凭证。"""
    return secrets.token_urlsafe(32)


def digest_token(token: str) -> str:
    """返回可索引但不可还原的凭证摘要。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_preview(token: str) -> str:
    """生成管理员可识别但不可用于登录的凭证预览。"""
    return f"{token[:8]}..."
