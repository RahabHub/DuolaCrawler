"""报告接口与历史文件兼容测试。

Author: Rahab
"""

from datetime import datetime, timedelta
from pathlib import Path

from app.models.system import Report, ReportDelivery
from app.models.user import User
from app.services.auth_tokens import digest_token
from app.services.report_files import resolve_report_file


def test_legacy_word_line_resolves_docx_path(tmp_path: Path):
    report_file = tmp_path / "weekly.docx"
    report_file.touch()

    resolved = resolve_report_file(
        f"Word: {report_file}",
        "docx",
        reports_dir=tmp_path,
    )

    assert resolved == report_file.resolve()


async def test_unauthenticated_report_download_returns_401(api_client):
    response = await api_client.get("/api/v1/reports/1/download/docx")

    assert response.status_code == 401


async def test_invalid_report_type_returns_400(api_client, db_session):
    token = "report-admin-token"
    db_session.add(User(
        token_hash=digest_token(token),
        token_prefix="report-a...",
        role="admin",
    ))
    await db_session.commit()

    response = await api_client.post(
        "/api/v1/reports/generate?report_type=yearly",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 400


async def test_report_list_exposes_version_events_and_delivery_summary(
    api_client,
    db_session,
):
    token = "report-viewer-token"
    now = datetime(2026, 8, 24, 8, 0)
    user = User(token_hash=digest_token(token), role="viewer")
    report = Report(
        report_type="weekly",
        period_key="2026-W35",
        version=2,
        period_start=now - timedelta(days=7),
        period_end=now,
        title="学院舆情周报 v2",
        summary="事件级摘要",
        stats={"event_count": 3, "attention_event_count": 1},
    )
    db_session.add_all([user, report])
    await db_session.flush()
    db_session.add_all([
        ReportDelivery(
            report_id=report.id,
            recipient_email="sent@example.com",
            status="sent",
        ),
        ReportDelivery(
            report_id=report.id,
            recipient_email="failed@example.com",
            status="failed",
        ),
        ReportDelivery(
            report_id=report.id,
            recipient_email="cancelled@example.com",
            status="cancelled",
        ),
    ])
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/reports?report_type=weekly",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    item = response.json()["data"]["items"][0]
    assert item["period_key"] == "2026-W35"
    assert item["version"] == 2
    assert item["event_count"] == 3
    assert item["attention_event_count"] == 1
    assert item["delivery"] == {
        "sent": 1,
        "failed": 1,
        "pending": 0,
        "cancelled": 1,
    }
