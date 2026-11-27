"""
情感分析与风险分类服务。
使用 DeepSeek API 批量分析帖子，结果写入数据库。
Author: Rahab
"""

import json
import logging
import math
from datetime import datetime, timedelta
from statistics import median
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

RISK_SYSTEM_PROMPT = """你是北京语言大学校园舆情分析助手。请从全校范围判断帖子需要被关注的程度；是否涉及信息科学学院仅作为归属标签，不能成为提高或降低关注度的主要依据。

“舆情关注度”不等同于“现实安全危险”。即使只是观点争论或口水战，只要出现性别对立、群体身份冲突、明显共鸣、评论或转发异常增长，也应提高等级，不能因尚未发展成线下事件而判为无风险。

对每个帖子判断是否包含以下风险类别(可多选):
- safety: 人身安全威胁、打架斗殴、食品安全事故、意外伤害
- school_complaint: 对信科院/老师/辅导员的投诉、指责、讽刺、阴阳怪气、不满
- reputation: 损害学院声誉的内容、负面爆料、引发广泛负面讨论
- mental_health: 自伤倾向、严重抑郁表达、绝望求助信号
- scam: 诈骗、虚假兼职、刷单、保证金骗局
- rumor: 未经证实的传言、虚假信息传播
- policy_violation: 违反校规、考试作弊、学术不端
- gender_conflict: 男女、女性/男性群体之间的对立、刻板印象或歧视争议
- collective_conflict: 学生群体、学院、年级、地域等身份群体之间的对立
- campus_governance: 军训、教学、宿舍、后勤或管理安排引发的集中质疑
- public_opinion: 本身未必危险，但互动异常、共鸣明显或正在扩散的校园话题
- normal: 无以上风险

对每个帖子输出:
- post_id: 帖子ID
- categories: 匹配的风险类别数组，至少包含 ["normal"] 如果无风险
- confidence: 0.0 到 1.0
- severity: "critical" / "high" / "medium" / "low" / "none"
- summary: 风险简述，20字以内，无风险则留空字符串
- college_relevant: 布尔值。只有帖子实际涉及信息科学学院及其教学、学生或管理事务才为 true；普通教务话题、泛技术讨论及仅卖相关教材不能据此归属学院

紧急程度判断标准:
- critical: 涉及人身安全、自伤、正在进行的违法犯罪、严重事故
- high: 全校范围的尖锐投诉/曝光、明显群体对立、快速扩散的话题、组织性抗议、大规模诈骗、严重违规
- medium: 一般性抱怨、群体争议、谣言传播、轻微违规，或互动量明显高于普通帖子
- low: 轻微负面情绪、个体牢骚
- none: 无风险

{fp_hint}
输出格式: 纯 JSON 数组，不包含 Markdown 代码块或其他文字。"""


_SEVERITY_ORDER = {
    "none": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

_GENDER_TERMS = (
    "女生", "男生", "女性", "男性", "男女", "性别", "女权", "男权",
    "大姑娘", "小绵羊", "娘炮", "媚男", "厌女", "厌男",
)
_COLLECTIVE_CONTEXT_TERMS = (
    "军训", "拉歌", "教官", "训练", "学院", "年级", "集体", "群体",
)


def _metric(value) -> float:
    """把可能为空的互动指标安全转换为非负数。"""
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def apply_public_opinion_floor(
    post: Post,
    risk: dict,
    *,
    sentiment: str = "unknown",
    baseline: list[dict] | None = None,
) -> dict:
    """用可解释的互动和议题信号补足模型容易遗漏的校园舆情。"""
    normalized = dict(risk or {})
    categories = {
        str(item) for item in normalized.get("categories", []) if item
    }
    text = str(getattr(post, "name", "") or "")
    # 身份词只表示讨论对象；必须同时有争议语境，或已有语义分类证据。
    has_gender_conflict = "gender_conflict" in categories or (
        any(term in text for term in _GENDER_TERMS)
        and any(term in text for term in (
            "歧视", "对立", "不如", "厌女", "厌男", "刻板印象", "性别矛盾",
        ))
    )
    has_collective_context = any(
        term in text for term in _COLLECTIVE_CONTEXT_TERMS
    )

    comments = _metric(getattr(post, "commentsum", 0))
    shares = _metric(getattr(post, "sharenum", 0))
    hot = _metric(getattr(post, "hot", 0))
    discussion = min(1.0, comments / 20.0)
    propagation = min(1.0, shares / 12.0)
    heat = min(1.0, math.log1p(hot) / math.log1p(5000))
    pressure = 0.45 * discussion + 0.35 * propagation + 0.20 * heat
    if baseline and len(baseline) >= 20:
        # 对数变换降低极端热帖影响，MAD 估计校园日常互动的稳健尺度。
        # 相对异常仅补充传播信号，不能单独证明冲突或安全风险。
        anomalies = []
        for field in ("commentsum", "sharenum"):
            samples = [math.log1p(_metric(row.get(field))) for row in baseline]
            center = median(samples)
            scale = max(1.4826 * median(abs(value - center) for value in samples), 0.5)
            deviation = (math.log1p(_metric(getattr(post, field, 0))) - center) / scale
            anomalies.append(min(1.0, max(0.0, deviation / 6)))
        pressure = max(pressure, 0.65 * anomalies[0] + 0.35 * anomalies[1])

    attention_level = "none"
    if pressure >= 0.78 or (
        has_gender_conflict and comments >= 15 and shares >= 8
    ):
        attention_level = "high"
    elif pressure >= 0.48 or (
        has_gender_conflict and (comments >= 6 or shares >= 4)
    ):
        attention_level = "medium"
    elif pressure >= 0.30:
        attention_level = "low"

    # 传播关注度和风险程度是两个维度。普通资讯即使互动很高，也只进入
    # 热度观察；只有明确的群体争议才使用互动信号抬高风险下限。
    has_conflict = has_gender_conflict or bool(categories & {
        "collective_conflict", "campus_governance", "school_complaint", "reputation",
    })
    floor = attention_level if has_conflict else "none"

    if has_gender_conflict:
        categories.add("gender_conflict")
    if has_gender_conflict and has_collective_context:
        categories.add("collective_conflict")
    if attention_level in {"medium", "high"}:
        categories.add("public_opinion")

    current = str(normalized.get("severity") or "none")
    substantive_categories = categories - {"normal", "public_opinion"}
    if not substantive_categories and sentiment in {
        "positive", "neutral", "unknown",
    }:
        current = "none"
    if _SEVERITY_ORDER.get(floor, 0) > _SEVERITY_ORDER.get(current, 0):
        normalized["severity"] = floor
        if not normalized.get("summary"):
            if has_gender_conflict:
                normalized["summary"] = "群体争议且讨论传播异常"
            else:
                normalized["summary"] = "互动明显高于普通帖子"
    else:
        normalized["severity"] = current

    if categories - {"normal"}:
        categories.discard("normal")
    normalized["categories"] = sorted(categories) or ["normal"]
    normalized["attention_score"] = round(pressure, 3)
    normalized["sentiment"] = sentiment
    return normalized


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
        .where(Post.ai_analyzed_at.is_(None), Post.is_deleted == False)
        .order_by(Post.last_updated_at.desc(), Post.id.desc())
        .limit(batch_size)
    )
    result = await db.execute(stmt)
    posts = list(result.scalars().all())

    if not posts:
        return 0

    logger.info(f"开始分析 {len(posts)} 条未处理帖子...")

    # 读取最近被标记为误报的帖子作为负样本
    fp_hint = await _get_false_positive_hint(db)
    baseline_rows = await db.execute(
        select(Post.commentsum, Post.sharenum)
        .where(Post.is_deleted == False, Post.createtime >= datetime.now() - timedelta(days=14))
        .order_by(Post.createtime.desc()).limit(300)
    )
    baseline = [dict(row._mapping) for row in baseline_rows]

    # 准备批量请求数据
    items = [
        {
            "post_id": p.id,
            "content": p.name[:800] if p.name else "",
            "hot": p.hot or 0,
            "comments_count": p.commentsum or 0,
            "likes_count": p.zansum or 0,
            "shares_count": p.sharenum or 0,
            "recent_comments": [
                comment.name[:160]
                for comment in (p.comments or [])[-8:]
                if comment.name
            ],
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
            if _valid_analysis(item, "sentiment"):
                sentiment_results[item["post_id"]] = item
    except Exception as e:
        logger.error(f"情感分析失败: {e}")

    try:
        risk_raw = await _analyze_batch(
            RISK_SYSTEM_PROMPT.format(fp_hint=fp_hint), items, "风险分类"
        )
        for item in (risk_raw or []):
            if _valid_analysis(item, "risk"):
                risk_results[item["post_id"]] = item
    except Exception as e:
        logger.error(f"风险分类失败: {e}")

    # 写入数据库
    analyzed_count = 0
    for post in posts:
        if post.id not in sentiment_results or post.id not in risk_results:
            # 缺失或无效的模型结果保留待处理状态，不覆盖上次有效判断。
            continue
        sentiment = sentiment_results.get(post.id, {})
        risk = apply_public_opinion_floor(
            post,
            risk_results.get(post.id, {}),
            sentiment=sentiment.get("sentiment", "unknown"),
            baseline=baseline,
        )

        post.sentiment_label = sentiment.get("sentiment", "unknown")
        post.sentiment_score = sentiment.get("confidence")
        post.risk_level = risk.get("severity", "none")
        post.risk_confidence = risk_results[post.id]["confidence"]
        if type(risk.get("college_relevant")) is bool:
            post.is_xinke_relevant = risk["college_relevant"]
            post.xinke_match_method = "llm"
        post.risk_categories = risk.get("categories", ["normal"])
        post.risk_summary = risk.get("summary", "")
        post.ai_analyzed_at = datetime.now()
        analyzed_count += 1

    await db.commit()
    logger.info(f"AI 分析完成: {analyzed_count} 条")

    return analyzed_count


def _valid_analysis(item, kind: str) -> bool:
    """只接受与帖子关联、类型完整且置信度有限的模型结果。"""
    if not isinstance(item, dict) or type(item.get("post_id")) is not int:
        return False
    confidence = item.get("confidence")
    if type(confidence) not in (int, float) or not math.isfinite(confidence):
        return False
    if not 0 <= confidence <= 1:
        return False
    if kind == "sentiment":
        return item.get("sentiment") in {"positive", "negative", "neutral", "urgent"}
    categories = item.get("categories")
    return (
        item.get("severity") in _SEVERITY_ORDER
        and isinstance(categories, list)
        and bool(categories)
        and all(isinstance(value, str) and value for value in categories)
    )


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

    item = {
        "post_id": post.id,
        "content": post.name[:800] if post.name else "",
        "hot": post.hot or 0,
        "comments_count": post.commentsum or 0,
        "likes_count": post.zansum or 0,
        "shares_count": post.sharenum or 0,
        "recent_comments": [
            comment.name[:160]
            for comment in (post.comments or [])[-8:]
            if comment.name
        ],
    }

    sentiment_result = await _analyze_batch(SENTIMENT_SYSTEM_PROMPT, [item], "单帖情感")
    fp_hint = await _get_false_positive_hint(db)
    risk_result = await _analyze_batch(
        RISK_SYSTEM_PROMPT.format(fp_hint=fp_hint),
        [item],
        "单帖风险",
    )

    sentiment_result = [s for s in sentiment_result if _valid_analysis(s, "sentiment") and s["post_id"] == post.id]
    risk_result = [r for r in risk_result if _valid_analysis(r, "risk") and r["post_id"] == post.id]
    if not sentiment_result or not risk_result:
        return False

    if sentiment_result:
        s = sentiment_result[0]
        post.sentiment_label = s.get("sentiment", "unknown")
        post.sentiment_score = s.get("confidence")

    r = apply_public_opinion_floor(
        post,
        risk_result[0] if risk_result else {},
        sentiment=post.sentiment_label or "unknown",
    )
    post.risk_level = r.get("severity", "none")
    post.risk_confidence = risk_result[0]["confidence"]
    if type(r.get("college_relevant")) is bool:
        post.is_xinke_relevant = r["college_relevant"]
        post.xinke_match_method = "llm"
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
    from app.models.event_alert import EventAlert

    r = await db.execute(
        select(Alert)
        .where(Alert.status == "false_positive")
        .order_by(Alert.triggered_at.desc())
        .limit(5)
    )
    fp_alerts = r.scalars().all()

    event_result = await db.execute(
        select(EventAlert)
        .where(EventAlert.status == "false_positive")
        .order_by(EventAlert.last_updated_at.desc())
        .limit(5)
    )
    event_false_positives = event_result.scalars().all()
    if not fp_alerts and not event_false_positives:
        return ""

    hints = ["以下内容此前被人工判定为误报，请避免把相似普通信息再次判为风险:"]
    for a in fp_alerts:
        post = (
            a.post or await db.get(Post, a.post_id)
            if a.post_id else None
        )
        if post:
            hints.append(f"- 帖{post.id}: {post.name[:150]} (误判原因: {a.resolution_note or '人工判定为误报'})")

    for alert in event_false_positives:
        reason = alert.resolution_note or "人工判定为事件误报"
        for post_id in (alert.evidence_post_ids or [])[:5]:
            post = await db.get(Post, post_id)
            if post:
                hints.append(
                    f"- 帖{post.id}: {post.name[:150]} "
                    f"(事件误判原因: {reason})"
                )

    return "\n".join(hints)
