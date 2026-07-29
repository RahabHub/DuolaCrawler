"""
报告管理 API — 生成、查看、下载报告。
Author: Rahab
"""

from fastapi import APIRouter, Depends, Query, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession
from pathlib import Path

from app.database import get_db, async_session_factory
from app.models.system import Report
from app.api.routes.users import get_current_user

router = APIRouter(
    prefix="/api/v1/reports",
    tags=["报告"],
    dependencies=[Depends(get_current_user)],
)

REPORTS_DIR = Path(__file__).parent.parent.parent.parent / "reports"


@router.get("")
async def list_reports(
    report_type: str = Query("weekly", description="weekly / monthly"),
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
):
    """报告列表。"""
    stmt = (
        select(Report)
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
                    "period_start": r.period_start.isoformat() if r.period_start else None,
                    "period_end": r.period_end.isoformat() if r.period_end else None,
                    "summary": r.summary,
                    "generated_at": r.generated_at.isoformat() if r.generated_at else None,
                    "email_sent": r.email_sent,
                }
                for r in reports
            ],
            "total": total,
        },
    }


@router.get("/{report_id}")
async def get_report_detail(report_id: int, db: AsyncSession = Depends(get_db)):
    """报告详情，包含完整统计数据和 Markdown 内容。"""
    report = await db.get(Report, report_id)
    if not report:
        raise HTTPException(404, "报告不存在")

    return {
        "code": 0,
        "data": {
            "id": report.id,
            "title": report.title,
            "report_type": report.report_type,
            "period_start": report.period_start.isoformat() if report.period_start else None,
            "period_end": report.period_end.isoformat() if report.period_end else None,
            "summary": report.summary,
            "full_content": report.full_content,
            "stats": report.stats,
            "generated_at": report.generated_at.isoformat() if report.generated_at else None,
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

    # 从 full_content 提取文件路径
    content = report.full_content or ""
    filepath = None
    for line in content.split("\n"):
        if fmt.upper() in line:
            filepath = line.split(": ", 1)[-1].strip()
            break

    if not filepath or not Path(filepath).exists():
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
):
    """
    手动触发生成报告。异步执行，返回报告 ID。
    """
    async with async_session_factory() as db:
        from app.services.reports import generate_report
        report = await generate_report(db, report_type)
        return {
            "code": 0,
            "data": {
                "id": report.id,
                "title": report.title,
                "generated_at": report.generated_at.isoformat() if report.generated_at else None,
            },
        }
