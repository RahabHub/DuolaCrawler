"""
高级搜索 API — 多关键词搜索、AI 语义搜索。
Author: Rahab
"""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.api.routes.users import get_current_user
from app.services.search import (
    SearchFilter,
    parse_keyword_query,
    execute_search,
    ai_search,
)

router = APIRouter(
    prefix="/api/v1/search",
    tags=["高级搜索"],
    dependencies=[Depends(get_current_user)],
)


@router.post("/advanced")
async def advanced_search(
    query: str = Query("", description="关键词: '宿舍 + 热水' 表示AND, '宿舍 热水' 表示OR"),
    period: Optional[str] = Query(None, description="时间快捷: today / week / month"),
    date_from: Optional[str] = Query(None, description="开始日期 YYYY-MM-DD"),
    date_to: Optional[str] = Query(None, description="结束日期 YYYY-MM-DD"),
    sentiment: Optional[str] = Query(None, description="positive / negative / neutral / urgent"),
    risk_level: Optional[str] = Query(None, description="critical / high / medium / low / none"),
    topic_id: Optional[int] = Query(None, description="话题 ID"),
    xinke_only: bool = Query(False, description="仅信科院相关"),
    source: str = Query("posts", description="posts / comments / all"),
    sort_by: str = Query("createtime", description="createtime / hot / commentsum / relevance"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """
    高级搜索: 多关键词 + 多维度筛选 + 匹配原因展示。
    支持 AND (+) 和 OR (空格) 关键词组合。
    """
    and_kw, or_kw = parse_keyword_query(query)

    now = datetime.now()
    period_map = {"today": timedelta(days=1), "week": timedelta(days=7), "month": timedelta(days=30)}
    df = date_from
    dt = date_to
    if period in period_map:
        df = (now - period_map[period]).strftime("%Y-%m-%d")
        dt = now.strftime("%Y-%m-%d")

    f = SearchFilter(
        keywords_and=and_kw,
        keywords_or=or_kw,
        date_from=datetime.strptime(df, "%Y-%m-%d") if df else None,
        date_to=datetime.strptime(dt, "%Y-%m-%d") if dt else None,
        sentiment=sentiment,
        risk_level=risk_level,
        topic_id=topic_id,
        xinke_only=xinke_only,
        source=source,
        sort_by=sort_by,
        page=page,
        page_size=page_size,
    )

    result = await execute_search(db, f)
    return {"code": 0, "data": result}


@router.post("/ai")
async def ai_semantic_search(
    query: str = Query(..., description="自然语言搜索, 例如: '帮我找最近关于信科院教学问题的帖子'"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """
    AI 语义搜索: 自然语言 → LLM 解析参数 → 执行搜索。
    LLM 只解析参数，不读取数据库。
    """
    result = await ai_search(db, query, page=page, page_size=page_size)
    return {"code": 0, "data": result}


@router.get("/suggestions")
async def search_suggestions():
    """搜索建议示例。"""
    return {
        "code": 0,
        "data": {
            "examples": [
                {"label": "关于辅导员的负面讨论", "query": "辅导员 投诉 负面 sentiment:negative"},
                {"label": "宿舍热水问题", "query": "宿舍 + 热水"},
                {"label": "最近一周的高风险帖子", "query": "period:week risk_level:high"},
                {"label": "信科院的课程投诉", "query": "信科 课程 + 投诉 xinke_only:true"},
                {"label": "AI搜索: 信科院教学问题", "query": "帮我找最近关于信科院教学问题的帖子"},
            ],
        },
    }
