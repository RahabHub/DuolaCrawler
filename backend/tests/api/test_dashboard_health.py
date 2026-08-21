"""仪表盘运行健康接口测试。

Author: Rahab
"""

from datetime import datetime, timedelta

from app.api.routes import dashboard as dashboard_routes
from app.models.system import CrawlLog
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_dashboard_exposes_healthy_collection_state(
    api_client,
    db_session,
    monkeypatch,
):
    token = "dashboard-health-viewer"
    now = datetime.now()
    db_session.add_all([
        User(token_hash=digest_token(token), role="viewer"),
        CrawlLog(
            crawl_type="full_sync",
            status="success",
            started_at=now - timedelta(minutes=6),
            finished_at=now - timedelta(minutes=5),
        ),
    ])
    await db_session.commit()
    monkeypatch.setattr(
        dashboard_routes,
        "_load_circuit_state",
        lambda: None,
        raising=False,
    )

    response = await api_client.get(
        "/api/v1/dashboard/system-health",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["status"] == "healthy"
    assert payload["last_run_status"] == "success"
    assert 0 <= payload["data_freshness_seconds"] < 600
