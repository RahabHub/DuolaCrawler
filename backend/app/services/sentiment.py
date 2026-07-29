"""
情感分析与风险分类服务。
使用 DeepSeek API 批量分析帖子，结果写入数据库。
Author: Rahab
"""

import json
import logging
from datetime import datetime
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.post import Post
from app.services.llm import chat_batch_json

logger = logging.getLogger(__name__)

# ============================================================
# Prompt 设计
# ============================================================

SENTIMENT_SYSTEM_PROMPT = """你是校园论坛内容分析助手。请对以下帖子列表中的每个帖子进行情感分析。

对每个帖子输出一个 JSON 对象，包含:
- post_id: 帖子ID (整数)
- sentiment: 情感标签，只能是以下之一:
  "positive" — 正面，如分享喜悦、感谢、赞美、积极建议
  "negative" — 负面，如抱怨、批评、不满情绪但非紧急
  "neutral" — 中性，纯信息分享、提问、讨论
  "urgent" — 紧急，包含安全威胁、人身伤害、自伤倾向、违法犯罪、严重冲突
- confidence: 置信度，0.0 到 1.0 之间
- reason: 简短理由，10字以内

urgent 的判断要谨慎: 只有明确涉及人身安全、自伤自杀、暴力威胁、正在进行的违法犯罪才标记为 urgent。
一般的抱怨和负面情绪标记为 negative 即可。

输出格式: 纯 JSON 数组，不包含 Markdown 代码块或其他文字。"""

RISK_SYSTEM_PROMPT = """你是校园安全监控助手。请对以下帖子进行风险分类，重点关注信息科学学院(信科院)相关内容。

对每个帖子判断是否包含以下风险类别(可多选):
- safety: 人身安全威胁、打架斗殴、食品安全事故、意外伤害
- school_complaint: 对信科院/老师/辅导员的投诉、指责、讽刺、阴阳怪气、不满
- reputation: 损害学院声誉的内容、负面爆料、引发广泛负面讨论
- mental_health: 自伤倾向、严重抑郁表达、绝望求助信号
- scam: 诈骗、虚假兼职、刷单、保证金骗局
- rumor: 未经证实的传言、虚假信息传播
- policy_violation: 违反校规、考试作弊、学术不端
- normal: 无以上风险

对每个帖子输出:
- post_id: 帖子ID
- categories: 匹配的风险类别数组，至少包含 ["normal"] 如果无风险
- confidence: 0.0 到 1.0
- severity: "critical" / "high" / "medium" / "low" / "none"
- summary: 风险简述，20字以内，无风险则留空字符串

紧急程度判断标准:
- critical: 涉及人身安全、自伤、正在进行的违法犯罪、严重事故
- high: 对学院的尖锐投诉/曝光、组织性抗议、大规模诈骗、严重违规
- medium: 一般性抱怨、谣言传播、轻微违规
- low: 轻微负面情绪、个体牢骚
- none: 无风险

{fp_hint}
输出格式: 纯 JSON 数组，不包含 Markdown 代码块或其他文字。"""


# ============================================================
# 分析方法
# ============================================================

async def analyze_unprocessed_posts(
    db: AsyncSession,
    batch_size: int = 20,
) -> int:
    """
    查找未分析的帖子，批量调用 LLM 进行情感分析和风险分类。
    返回本批次处理的帖子数。
    """
    # 查找 ai_analyzed_at 为 NULL 的帖子
    stmt = (
        select(Post)
        .where(Post.ai_analyzed_at.is_(None))
        .limit(batch_size)
    )
    result = await db.execute(stmt)
    posts = list(result.scalars().all())

    if not posts:
        return 0

    logger.info(f"开始分析 {len(posts)} 条未处理帖子...")

    # 读取最近被标记为误报的帖子作为负样本
    fp_hint = await _get_false_positive_hint(db)

    # 准备批量请求数据
    items = [
        {
            "post_id": p.id,
            "content": p.name[:800] if p.name else "",
        }
        for p in posts
    ]

    # 并行调用两个分析
    sentiment_results = {}
    risk_results = {}

    try:
        sentiment_raw = await _analyze_batch(
            SENTIMENT_SYSTEM_PROMPT, items, "帖子情感分析"
        )
        for item in (sentiment_raw or []):
            sentiment_results[item.get("post_id")] = item
    except Exception as e:
        logger.error(f"情感分析失败: {e}")

    try:
        risk_raw = await _analyze_batch(
            RISK_SYSTEM_PROMPT.format(fp_hint=fp_hint), items, "风险分类"
        )
        for item in (risk_raw or []):
            risk_results[item.get("post_id")] = item
    except Exception as e:
        logger.error(f"风险分类失败: {e}")

    # 写入数据库
    analyzed_count = 0
    for post in posts:
        sentiment = sentiment_results.get(post.id, {})
        risk = risk_results.get(post.id, {})

        post.sentiment_label = sentiment.get("sentiment", "unknown")
        post.sentiment_score = sentiment.get("confidence")
        post.risk_level = risk.get("severity", "none")
        post.risk_categories = risk.get("categories", ["normal"])
        post.risk_summary = risk.get("summary", "")
        post.ai_analyzed_at = datetime.now()
        analyzed_count += 1

    await db.commit()
    logger.info(f"AI 分析完成: {analyzed_count} 条")

    return analyzed_count


async def _analyze_batch(
    system_prompt: str,
    items: list[dict],
    task_name: str,
) -> list:
    """执行批量 LLM 分析，带解析容错。"""
    try:
        result = await _async_chat_batch_json(system_prompt, items)
        if isinstance(result, list):
            return result
        # 有时 LLM 返回 {"posts": [...]} 而不是直接的数组
        if isinstance(result, dict):
            for key in result:
                if isinstance(result[key], list):
                    return result[key]
            # 可能是单条结果
            if "post_id" in result:
                return [result]
        logger.warning(f"{task_name}: 无法解析响应格式: {str(result)[:200]}")
        return []
    except json.JSONDecodeError as e:
        logger.error(f"{task_name}: JSON 解析失败: {e}")
        return []
    except Exception as e:
        logger.error(f"{task_name}: 未知错误: {e}")
        return []


async def _async_chat_batch_json(
    system_prompt: str,
    items: list[dict],
) -> list:
    """同步 LLM 调用的异步包装。"""
    import asyncio
    return await asyncio.to_thread(
        chat_batch_json,
        system_prompt=system_prompt,
        items=items,
        batch_field="posts",
        model=settings.LLM_MODEL_SIMPLE,
    )


# ============================================================
# 单条分析 (用于新帖即时分析)
# ============================================================

async def analyze_single_post(db: AsyncSession, post_id: int) -> bool:
    """对新入库的单条帖子进行即时 AI 分析。"""
    post = await db.get(Post, post_id)
    if not post:
        return False

    item = {"post_id": post.id, "content": post.name[:800] if post.name else ""}

    sentiment_result = await _analyze_batch(SENTIMENT_SYSTEM_PROMPT, [item], "单帖情感")
    risk_result = await _analyze_batch(RISK_SYSTEM_PROMPT, [item], "单帖风险")

    if sentiment_result:
        s = sentiment_result[0]
        post.sentiment_label = s.get("sentiment", "unknown")
        post.sentiment_score = s.get("confidence")

    if risk_result:
        r = risk_result[0]
        post.risk_level = r.get("severity", "none")
        post.risk_categories = r.get("categories", ["normal"])
        post.risk_summary = r.get("summary", "")

    post.ai_analyzed_at = datetime.now()
    await db.commit()
    return True


async def _get_false_positive_hint(db: AsyncSession) -> str:
    """
    读取最近被标记为误报的告警及其关联帖子，生成负样本提示。
    注入 LLM 提示词以避免重复犯错。
    """
    from app.models.alert import Alert

    r = await db.execute(
        select(Alert)
        .where(Alert.status == "false_positive")
        .order_by(Alert.triggered_at.desc())
        .limit(5)
    )
    fp_alerts = r.scalars().all()

    if not fp_alerts:
        return ""

    hints = ["以下帖子此前被误判为风险，请本次分析时注意避免类似误判:"]
    for a in fp_alerts:
        post = a.post or await db.get(Post, a.post_id) if a.post_id else None
        if post:
            hints.append(f"- 帖{post.id}: {post.name[:150]} (误判原因: {a.resolution_note or '人工判定为误报'})")

    return "\n".join(hints)
