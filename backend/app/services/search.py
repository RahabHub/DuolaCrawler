"""
高级搜索服务 — 多关键词、多源搜索、AI 语义搜索。
Author: Rahab
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select, func, desc, or_, and_, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.post import Post, Comment
from app.services.llm import _chat

logger = logging.getLogger(__name__)


@dataclass
class SearchFilter:
    """结构化搜索条件。"""
    keywords_and: list[str] = field(default_factory=list)
    keywords_or: list[str] = field(default_factory=list)
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    sentiment: Optional[str] = None
    risk_level: Optional[str] = None
    topic_id: Optional[int] = None
    xinke_only: bool = False
    source: str = "posts"  # posts / comments / all
    sort_by: str = "createtime"
    page: int = 1
    page_size: int = 20


def parse_keyword_query(raw: str) -> tuple[list[str], list[str]]:
    """
    解析用户输入的关键词字符串。
    "宿舍 + 热水" → AND: ["宿舍", "热水"]
    "宿舍 热水" → OR:  ["宿舍", "热水"]
    "宿舍+热水 + 空调" → AND: ["宿舍+热水", "空调"]
    """
    if not raw or not raw.strip():
        return [], []

    and_keywords = []
    or_keywords = []

    parts = raw.strip().split()
    for part in parts:
        if "+" in part:
            sub_parts = [s.strip() for s in part.split("+") if s.strip()]
            and_keywords.extend(sub_parts)
        else:
            or_keywords.append(part.strip())

    return and_keywords, or_keywords


async def execute_search(
    db: AsyncSession,
    f: SearchFilter,
) -> dict:
    """
    执行结构化搜索，返回帖子列表 + 匹配信息。
    """
    base_where = [Post.is_deleted == False]

    # 关键词条件
    keyword_conditions = []
    for kw in f.keywords_and:
        keyword_conditions.append(Post.name.contains(kw))
    for kw in f.keywords_or:
        keyword_conditions.append(Post.name.contains(kw))

    if f.keywords_and and f.keywords_or:
        # AND 组必须全部满足, OR 组满足至少一个
        and_conds = [Post.name.contains(kw) for kw in f.keywords_and]
        or_conds = [Post.name.contains(kw) for kw in f.keywords_or]
        base_where.append(and_(*and_conds))
        base_where.append(or_(*or_conds))
    elif f.keywords_and:
        base_where.append(and_(*[Post.name.contains(kw) for kw in f.keywords_and]))
    elif f.keywords_or:
        base_where.append(or_(*[Post.name.contains(kw) for kw in f.keywords_or]))

    # 时间
    if f.date_from:
        base_where.append(Post.createtime >= f.date_from)
    if f.date_to:
        base_where.append(Post.createtime <= f.date_to)

    # 情感/风险
    if f.sentiment:
        base_where.append(Post.sentiment_label == f.sentiment)
    if f.risk_level:
        if f.risk_level == "none":
            base_where.append(Post.risk_level == "none")
        else:
            base_where.append(Post.risk_level == f.risk_level)

    if f.topic_id:
        base_where.append(Post.topic_id == f.topic_id)
    if f.xinke_only:
        base_where.append(Post.is_xinke_relevant == True)

    where_clause = and_(*base_where)

    # 排序
    sort_col = {
        "createtime": Post.createtime,
        "hot": Post.hot,
        "commentsum": Post.commentsum,
        "zansum": Post.zansum,
        "relevance": Post.hot,
    }.get(f.sort_by, Post.createtime)

    # 查总数
    count_stmt = select(func.count(Post.id)).where(where_clause)
    total = (await db.execute(count_stmt)).scalar() or 0

    # 查帖子
    stmt = (
        select(Post)
        .where(where_clause)
        .order_by(desc(sort_col))
        .limit(f.page_size)
        .offset((f.page - 1) * f.page_size)
    )
    posts = (await db.execute(stmt)).scalars().all()

    # 构建结果 + 匹配原因
    all_terms = f.keywords_and + f.keywords_or
    items = []
    for p in posts:
        match_reasons = []
        highlights = []
        content = p.name or ""

        for term in all_terms:
            if term.lower() in content.lower():
                match_reasons.append(f"正文包含「{term}」")
                # 提取关键词周围上下文
                idx = content.lower().find(term.lower())
                start = max(0, idx - 20)
                end = min(len(content), idx + len(term) + 20)
                snippet = content[start:end]
                if start > 0:
                    snippet = "..." + snippet
                if end < len(content):
                    snippet = snippet + "..."
                highlights.append(snippet)

        # AI 分析补充原因
        if p.risk_summary and p.risk_level not in ("none", "low"):
            match_reasons.append(f"AI判定: {p.risk_summary}")
        if p.sentiment_label == "negative":
            match_reasons.append("情感倾向: 负面")

        items.append({
            "id": p.id,
            "name": p.name,
            "nickname": p.nickname,
            "topic_name": p.topic_name,
            "createtime": p.createtime.isoformat() if p.createtime else None,
            "hot": p.hot,
            "commentsum": p.commentsum,
            "zansum": p.zansum,
            "sharenum": p.sharenum,
            "sentiment_label": p.sentiment_label,
            "sentiment_score": p.sentiment_score,
            "risk_level": p.risk_level,
            "risk_summary": p.risk_summary,
            "is_xinke_relevant": p.is_xinke_relevant,
            "match_reasons": match_reasons,
            "highlights": highlights[:3],
        })

    # 如果搜索来源包含评论
    comment_results = []
    if f.source in ("comments", "all") and all_terms:
        comment_where = []
        for kw in all_terms:
            comment_where.append(Comment.name.contains(kw))
        c_stmt = (
            select(Comment)
            .where(or_(*comment_where))
            .order_by(desc(Comment.createtime))
            .limit(30)
        )
        comments = (await db.execute(c_stmt)).scalars().all()
        for c in comments:
            comment_results.append({
                "comment_id": c.id,
                "post_id": c.post_id,
                "content": c.name,
                "username": c.username,
                "createtime": c.createtime.isoformat() if c.createtime else None,
                "match_reason": "评论命中关键词",
            })

    return {
        "items": items,
        "total": total,
        "page": f.page,
        "page_size": f.page_size,
        "comment_hits": comment_results,
        "all_terms": all_terms,
    }


async def ai_search(
    db: AsyncSession,
    query: str,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """
    AI 语义搜索: 自然语言 → LLM 解析为 SearchFilter → 执行搜索 → 返回结果。
    LLM 只负责参数解析，不接触实际数据。
    """
    # 让 LLM 从自然语言中提取搜索参数
    filter_json = await _parse_search_intent(query)
    if not filter_json:
        return {"error": "无法理解搜索意图，请尝试更具体的描述", "items": [], "total": 0}

    # 构建 SearchFilter
    and_kw, or_kw = parse_keyword_query(filter_json.get("keywords", ""))

    now = datetime.now()
    period_map = {"today": timedelta(days=1), "week": timedelta(days=7), "month": timedelta(days=30)}
    date_from = None
    if filter_json.get("period") in period_map:
        date_from = now - period_map[filter_json["period"]]
    if filter_json.get("date_from"):
        try:
            date_from = datetime.strptime(filter_json["date_from"], "%Y-%m-%d")
        except ValueError:
            pass

    date_to = None
    if filter_json.get("date_to"):
        try:
            date_to = datetime.strptime(filter_json["date_to"], "%Y-%m-%d")
        except ValueError:
            pass

    f = SearchFilter(
        keywords_and=and_kw,
        keywords_or=or_kw,
        date_from=date_from,
        date_to=date_to,
        sentiment=filter_json.get("sentiment"),
        risk_level=filter_json.get("risk_level"),
        xinke_only=filter_json.get("xinke_only", False),
        source=filter_json.get("source", "posts"),
        sort_by=filter_json.get("sort_by", "createtime"),
        page=page,
        page_size=page_size,
    )

    result = await execute_search(db, f)
    result["ai_summary"] = filter_json.get("explanation", "")
    result["parsed_filters"] = {
        "keywords": filter_json.get("keywords", ""),
        "period": filter_json.get("period"),
        "sentiment": f.sentiment,
        "risk_level": f.risk_level,
        "source": f.source,
    }
    return result


async def _parse_search_intent(query: str) -> Optional[dict]:
    """用 LLM 将自然语言搜索意图解析为结构化参数。"""
    prompt = f"""将用户的搜索意图解析为 JSON 参数。

用户输入: "{query}"

提取以下字段 (没有则省略):
- keywords: 搜索关键词，多个词用空格分隔。例如 "宿舍 热水" 表示找包含"宿舍"或"热水"的帖子。"宿舍 + 热水" 表示同时包含两者。
- period: 时间范围，可选 today / week / month
- date_from / date_to: 具体日期 YYYY-MM-DD
- sentiment: positive / negative / neutral / urgent
- risk_level: critical / high / medium / low / none
- xinke_only: 是否仅搜索信科院相关 (true/false)
- source: posts / comments / all
- sort_by: createtime / hot / commentsum
- explanation: 一句话解释你的搜索策略 (20字以内)

只返回 JSON:"""

    try:
        raw = _chat(
            system_prompt="你是搜索参数解析器。只返回 JSON，不要解释。",
            user_message=prompt,
            max_tokens=400,
            temperature=0.0,
        )
        raw = raw.strip().strip("```json").strip("```").strip()
        return json.loads(raw)
    except Exception as e:
        logger.warning(f"AI 搜索意图解析失败: {e}")
        return None
