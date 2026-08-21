"""信息科学学院每日舆情简报。

简报完全基于本地结构化数据生成，不依赖大模型，适合单机低值守运行。

Author: Rahab
"""

from datetime import datetime, timedelta
from html import escape

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.system import Report
from app.services.report_delivery import deliver_report_to_operators

_RISK_LABELS = {
    "critical": "严重",
    "high": "高风险",
    "medium": "中风险",
    "low": "低风险",
    "none": "常规",
}


def _build_markdown(now: datetime, events: list[dict], attention_count: int) -> str:
    lines = [
        f"# 信息科学学院舆情每日简报（{now:%Y-%m-%d}）",
        "",
        "## 今日结论",
        (
            f"过去 24 小时共有 {attention_count} 个事件需要关注。"
            if attention_count
            else "过去 24 小时未发现需要人工介入的事件，系统继续自动监测。"
        ),
        "",
        "## 重点事件",
    ]
    if not events:
        lines.append("- 暂无新增学院重点事件。")
    for item in events:
        lines.extend([
            f"- [{item['risk_label']}] {item['title']}",
            f"  - {item['summary'] or '暂无摘要'}",
            f"  - 证据 {item['evidence_count']} 条，最近活动 {item['last_activity_at']}",
        ])
    lines.extend([
        "",
        "## 运行说明",
        "本简报由系统根据本地事件、风险和证据记录自动生成，不替代人工事实认定。",
    ])
    return "\n".join(lines)


def _build_html(now: datetime, events: list[dict], attention_count: int) -> str:
    rows = []
    base_url = escape(settings.FRONTEND_BASE_URL, quote=True)
    for item in events:
        rows.append(f"""
        <section style="padding:14px 0;border-top:1px solid #dbe4e8;">
          <p style="margin:0 0 4px;color:#607586;font-size:12px;">{escape(item['risk_label'])} · {item['evidence_count']} 条证据</p>
          <h3 style="margin:0 0 6px;color:#172b3a;">{escape(item['title'])}</h3>
          <p style="margin:0 0 8px;color:#405565;">{escape(item['summary'] or '暂无摘要')}</p>
          <a href="{base_url}/events/{item['id']}" style="color:#087e8b;">查看事件与时间线</a>
        </section>
        """)
    conclusion = (
        f"过去 24 小时有 {attention_count} 个事件需要关注。"
        if attention_count
        else "过去 24 小时无需人工介入，系统继续自动监测。"
    )
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:680px;margin:0 auto;">
      <header style="padding:18px 20px;background:#112b3d;color:white;">
        <p style="margin:0 0 4px;color:#a9bdc9;font-size:12px;">信息科学学院 · {now:%Y-%m-%d}</p>
        <h2 style="margin:0;">舆情每日简报</h2>
      </header>
      <main style="padding:16px 20px;border:1px solid #dbe4e8;border-top:0;">
        <p style="margin:0 0 12px;font-weight:bold;">{escape(conclusion)}</p>
        {''.join(rows) if rows else '<p style="color:#607586;">暂无新增学院重点事件。</p>'}
      </main>
    </div>
    """


async def generate_and_send_daily_brief(
    db: AsyncSession,
    *,
    now: datetime | None = None,
) -> Report:
    """幂等生成当日简报并发送给管理员和分析员。"""
    current = now or datetime.now()
    day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    existing = await db.scalar(
        select(Report).where(
            Report.report_type == "daily",
            Report.period_end >= day_start,
            Report.period_end < day_end,
        ).order_by(desc(Report.id))
    )
    if existing is not None and existing.email_sent:
        return existing

    period_start = current - timedelta(hours=24)
    events_result = await db.execute(
        select(PublicOpinionEvent)
        .where(
            PublicOpinionEvent.status == "active",
            PublicOpinionEvent.last_activity_at >= period_start,
        )
        .options(selectinload(PublicOpinionEvent.members))
        .order_by(
            desc(PublicOpinionEvent.college_relevance),
            desc(PublicOpinionEvent.burst_score),
            desc(PublicOpinionEvent.last_activity_at),
        )
        .limit(10)
    )
    events = list(events_result.scalars().all())
    alert_rows = await db.execute(
        select(EventAlert).where(
            EventAlert.event_id.in_([event.id for event in events] or [-1]),
            EventAlert.status.in_({"new", "acknowledged"}),
        )
    )
    alert_by_event = {
        alert.event_id: alert for alert in alert_rows.scalars().all()
    }
    items = []
    for event in events:
        alert = alert_by_event.get(event.id)
        items.append({
            "id": event.id,
            "title": event.title,
            "summary": event.summary,
            "risk_label": _RISK_LABELS.get(
                alert.severity if alert else event.risk_level,
                "常规",
            ),
            "evidence_count": len(alert.evidence_post_ids or []) if alert else len(event.members),
            "last_activity_at": event.last_activity_at.strftime("%m-%d %H:%M"),
        })
    attention_count = sum(
        alert.severity in {"critical", "high"}
        for alert in alert_by_event.values()
    )
    markdown = _build_markdown(current, items, attention_count)
    summary = (
        f"过去24小时有 {attention_count} 个事件需要关注。"
        if attention_count
        else "过去24小时无需人工介入，系统继续自动监测。"
    )
    report = existing or Report(
        report_type="daily",
        period_key=current.strftime("%Y-%m-%d"),
        version=1,
        content_format="event_markdown",
        generation_status="ready",
        period_start=period_start,
        period_end=current,
        title=f"信息科学学院舆情每日简报 ({current:%Y-%m-%d})",
    )
    report.summary = summary
    report.full_content = markdown
    report.stats = {
        "attention_count": attention_count,
        "events": items,
    }
    if existing is None:
        db.add(report)
    await db.commit()
    body_html = _build_html(current, items, attention_count)
    await deliver_report_to_operators(
        db,
        report,
        now=current,
        body_html=body_html,
    )
    return report
