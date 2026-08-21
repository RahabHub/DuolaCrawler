"""事件告警处置与角色权限 API 测试。

Author: Rahab
"""

from datetime import datetime

from sqlalchemy import func, select

from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert, EventAlertChange
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_analyst_can_claim_and_acknowledge_event_alert(
    api_client,
    db_session,
):
    token = "event-alert-analyst"
    analyst = User(token_hash=digest_token(token), role="analyst")
    event = PublicOpinionEvent(
        title="课程服务争议",
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    db_session.add_all([analyst, event])
    await db_session.flush()
    alert = EventAlert(
        event_id=event.id,
        fingerprint="a" * 64,
        severity="high",
        risk_score=0.72,
        status="new",
        evidence_post_ids=[701],
        first_triggered_at=datetime(2026, 8, 20, 10),
        last_updated_at=datetime(2026, 8, 20, 10),
    )
    db_session.add(alert)
    await db_session.commit()

    response = await api_client.put(
        f"/api/v1/event-alerts/{alert.id}",
        params={"status": "acknowledged", "owner_user_id": analyst.id},
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    await db_session.refresh(alert)
    assert alert.status == "acknowledged"
    assert alert.owner_user_id == analyst.id
    assert alert.acknowledged_at is not None
    change_count = await db_session.scalar(
        select(func.count(EventAlertChange.id))
    )
    assert change_count == 2


async def test_event_alert_list_includes_event_and_owner_context(
    api_client,
    db_session,
):
    token = "event-alert-list-analyst"
    analyst = User(
        token_hash=digest_token(token),
        role="analyst",
        nickname="值班分析员",
    )
    event = PublicOpinionEvent(
        title="学院课程舆情",
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
        college_relevance=0.9,
    )
    db_session.add_all([analyst, event])
    await db_session.flush()
    db_session.add(EventAlert(
        event_id=event.id,
        fingerprint="b" * 64,
        severity="high",
        risk_score=0.7,
        status="new",
        owner_user_id=analyst.id,
        evidence_post_ids=[721, 722],
        first_triggered_at=datetime(2026, 8, 20, 10),
        last_updated_at=datetime(2026, 8, 20, 10),
    ))
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/event-alerts?status=new",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    item = response.json()["data"]["items"][0]
    assert item["event_title"] == "学院课程舆情"
    assert item["owner_name"] == "值班分析员"
    assert item["evidence_count"] == 2


async def test_event_alert_detail_exposes_change_history_and_evidence_links(
    api_client,
    db_session,
):
    token = "event-alert-detail-viewer"
    viewer = User(token_hash=digest_token(token), role="viewer")
    event = PublicOpinionEvent(
        title="学院教学事件",
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    db_session.add_all([viewer, event])
    await db_session.flush()
    alert = EventAlert(
        event_id=event.id,
        fingerprint="c" * 64,
        severity="medium",
        risk_score=0.5,
        status="new",
        evidence_post_ids=[731],
        first_triggered_at=datetime(2026, 8, 20, 10),
        last_updated_at=datetime(2026, 8, 20, 10),
    )
    db_session.add(alert)
    await db_session.flush()
    db_session.add(EventAlertChange(
        event_alert_id=alert.id,
        change_type="created",
        current_severity="medium",
        current_score=0.5,
        evidence_added=[731],
        created_at=datetime(2026, 8, 20, 10),
    ))
    await db_session.commit()

    response = await api_client.get(
        f"/api/v1/event-alerts/{alert.id}",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["event_url"] == f"/events/{event.id}"
    assert payload["evidence_urls"] == ["/posts/731"]
    assert payload["changes"][0]["change_type"] == "created"


async def test_viewer_cannot_change_event_alert_status(api_client, db_session):
    token = "event-alert-readonly"
    viewer = User(token_hash=digest_token(token), role="viewer")
    event = PublicOpinionEvent(
        title="只读告警",
        first_seen_at=datetime(2026, 8, 20, 9),
        last_activity_at=datetime(2026, 8, 20, 10),
    )
    db_session.add_all([viewer, event])
    await db_session.flush()
    alert = EventAlert(
        event_id=event.id,
        fingerprint="d" * 64,
        severity="high",
        risk_score=0.7,
        status="new",
        evidence_post_ids=[],
        first_triggered_at=datetime(2026, 8, 20, 10),
        last_updated_at=datetime(2026, 8, 20, 10),
    )
    db_session.add(alert)
    await db_session.commit()

    response = await api_client.put(
        f"/api/v1/event-alerts/{alert.id}",
        params={"status": "acknowledged"},
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 403


async def test_attention_filter_hides_automated_and_finished_alerts(
    api_client,
    db_session,
):
    token = "event-alert-attention-viewer"
    viewer = User(token_hash=digest_token(token), role="viewer")
    events = [
        PublicOpinionEvent(
            title=title,
            first_seen_at=datetime(2026, 8, 20, 9),
            last_activity_at=datetime(2026, 8, 20, 10),
        )
        for title in ["严重待决策", "中风险自动监测", "已解决事项"]
    ]
    db_session.add_all([viewer, *events])
    await db_session.flush()
    db_session.add_all([
        EventAlert(
            event_id=events[0].id,
            fingerprint="e" * 64,
            severity="critical",
            risk_score=0.9,
            status="new",
            evidence_post_ids=[801],
            first_triggered_at=datetime(2026, 8, 20, 10),
            last_updated_at=datetime(2026, 8, 20, 10),
        ),
        EventAlert(
            event_id=events[1].id,
            fingerprint="f" * 64,
            severity="medium",
            risk_score=0.5,
            status="new",
            evidence_post_ids=[802],
            first_triggered_at=datetime(2026, 8, 20, 10),
            last_updated_at=datetime(2026, 8, 20, 10),
        ),
        EventAlert(
            event_id=events[2].id,
            fingerprint="1" * 64,
            severity="high",
            risk_score=0.7,
            status="resolved",
            evidence_post_ids=[803],
            first_triggered_at=datetime(2026, 8, 20, 10),
            last_updated_at=datetime(2026, 8, 20, 10),
        ),
    ])
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/event-alerts?attention_only=true",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["total"] == 1
    assert [item["event_title"] for item in payload["items"]] == [
        "严重待决策"
    ]
