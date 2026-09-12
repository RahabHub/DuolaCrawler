"""
DeepSeek LLM 客户端封装。
处理 API 调用、重试、批量请求。
Author: Rahab
"""

import json
import logging
from typing import Optional

from openai import OpenAI

from app.config import settings

logger = logging.getLogger(__name__)

_client: Optional[OpenAI] = None


def _get_client() -> OpenAI:
    """延迟初始化 OpenAI 客户端 (兼容 DeepSeek API)。"""
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=settings.DEEPSEEK_API_KEY,
            base_url=settings.DEEPSEEK_BASE_URL,
        )
    return _client


def _chat(
    system_prompt: str,
    user_message: str,
    model: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 2048,
    timeout: float | None = None,
) -> str:
    """
    调用 LLM 聊天接口，返回文本响应。
    失败时自动重试一次。
    """
    client = _get_client()
    request_client = (
        client.with_options(timeout=timeout, max_retries=0)
        if timeout is not None
        else client
    )
    model = model or settings.LLM_MODEL_SIMPLE
    attempt_count = 1 if timeout is not None else 2

    for attempt in range(attempt_count):
        try:
            response = request_client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_message},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content
            return content.strip() if content else ""
        except Exception as e:
            logger.warning(f"LLM 调用失败 (attempt {attempt + 1}): {e}")
            if attempt + 1 < attempt_count:
                continue
            raise

    return ""


def chat_json(
    system_prompt: str,
    user_message: str,
    model: Optional[str] = None,
    temperature: float = 0.1,
    timeout: float | None = None,
) -> list | dict:
    """
    调用 LLM 并解析 JSON 响应。
    自动去除 Markdown 代码块包裹 (```json ... ```)。
    """
    raw = _chat(
        system_prompt,
        user_message,
        model=model,
        temperature=temperature,
        timeout=timeout,
    )

    # 清理 Markdown 代码块
    if raw.startswith("```"):
        lines = raw.split("\n")
        # 去掉首行的 ```json 和末行的 ```
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        raw = "\n".join(lines)

    return json.loads(raw)


def chat_batch_json(
    system_prompt: str,
    items: list[dict],
    batch_field: str = "posts",
    model: Optional[str] = None,
) -> list:
    """
    批量分析：将多个条目打包为一个 JSON 数组发送给 LLM，
    返回解析后的列表。比逐条调用减少约 15 倍 API 开销。
    """
    user_message = json.dumps({batch_field: items}, ensure_ascii=False, indent=2)
    return chat_json(system_prompt, user_message, model=model)
