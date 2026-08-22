"""
报告管理 API — 生成、查看、下载报告。
Author: Rahab
"""

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from pathlib import Path

from app.database import get_db
from app.models.system import Report
from app.api.routes.users import get_current_user, require_analyst
from app.services.report_files import resolve_report_file

router = APIRouter(
    prefix="/api/v1/reports",
    tags=["报告"],
    dependencies=[Depends(get_current_user)],
)

REPORTS_DIR = Path(__file__).parent.parent.parent.parent / "reports"


def _delivery_summary(report: Report) -> dict[str, int]:
    """汇总报告投递结果，避免列表接口暴露收件人信息。"""
    summary = {"sent": 0, "failed": 0, "pending": 0, "cancelled": 0}
    for delivery in report.deliveries:
        status = delivery.status if delivery.status in summary else "pending"
        summary[status] += 1
    return summary


@router.get("")
async def list_reports(
    report_type: str = Query("weekly", description="daily / weekly / monthly"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """报告列表。"""
    stmt = (
        select(Report)
        .options(selectinload(Report.deliveries))
        .where(Report.report_type == report_type)
        .order_by(desc(Report.generated_at))
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    count_stmt = select(func.count(Report.id)).where(Report.report_type == report_type)

    total = (await db.execute(count_stmt)).scalar()
    reports = (await db.execute(stmt)).scalars().all()

    return {
        "code": 0,
        "data": {
            "items": [
                {
                    "id": r.id,
                    "title": r.title,
                    "report_type": r.report_type,
                    "period_key": r.period_key,
                    "version": r.version,
                    "content_format": r.content_format,
                    "generation_status": r.generation_status,
                    "period_start": r.period_start.isoformat() if r.period_start else None,
                    "period_end": r.period_end.isoformat() if r.period_end else None,
                    "summary": r.summary,
                    "generated_at": r.generated_at.isoformat() if r.generated_at else None,
                    "email_sent": r.email_sent,
                    "event_count": (r.stats or {}).get("event_count", 0),
                    "attention_event_count": (r.stats or {}).get(
                        "attention_event_count", 0
                    ),
                    "delivery": _delivery_summary(r),
                }
                for r in reports
            ],
            "total": total,
        },
    }


@router.get("/{report_id}")
async def get_report_detail(report_id: int, db: AsyncSession = Depends(get_db)):
    """报告详情，包含完整统计数据和 Markdown 内容。"""
    report = (
        await db.execute(
            select(Report)
            .options(selectinload(Report.deliveries))
            .where(Report.id == report_id)
        )
    ).scalar_one_or_none()
    if not report:
        raise HTTPException(404, "报告不存在")

    return {
        "code": 0,
        "data": {
            "id": report.id,
            "title": report.title,
            "report_type": report.report_type,
            "period_key": report.period_key,
            "version": report.version,
            "content_format": report.content_format,
            "generation_status": report.generation_status,
            "period_start": report.period_start.isoformat() if report.period_start else None,
            "period_end": report.period_end.isoformat() if report.period_end else None,
            "summary": report.summary,
            "full_content": report.full_content,
            "stats": report.stats,
            "generated_at": report.generated_at.isoformat() if report.generated_at else None,
            "delivery": _delivery_summary(report),
        },
    }


@router.get("/{report_id}/download/{fmt}")
async def download_report(report_id: int, fmt: str, db: AsyncSession = Depends(get_db)):
    """下载报告文件 (docx 或 pdf)。"""
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "报告不存在")

    if fmt not in ("docx", "pdf"):
        raise HTTPException(400, "格式仅支持 docx 或 pdf")

    filepath = resolve_report_file(
        report.full_content or "",
        fmt,
        reports_dir=REPORTS_DIR,
    )
    if filepath is None:
        raise HTTPException(404, f"报告{fmt.upper()}文件不存在，可能已被清理")

    filename = f"{report.title}.{fmt}"
    return FileResponse(
        path=filepath,
        filename=filename,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document" if fmt == "docx" else "application/pdf",
    )


@router.post("/generate")
async def trigger_generate(
    report_type: str = Query("weekly", description="weekly / monthly"),
    _analyst = Depends(require_analyst),
):
    """
    手动提交报告生成任务，返回 Celery 任务 ID。
    """
    if report_type not in {"weekly", "monthly"}:
        raise HTTPException(400, "报告类型仅支持 weekly 或 monthly")

    from app.tasks.reporting import generate_report_task

    task = generate_report_task.delay(report_type, True)
    return {
        "code": 0,
        "data": {
            "task_id": task.id,
            "status": "queued",
        },
    }
