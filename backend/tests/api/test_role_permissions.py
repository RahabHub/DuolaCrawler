"""角色权限矩阵测试。

Author: Rahab
"""

from app.models.alert import AlertRule
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_viewer_cannot_modify_global_alert_rule(api_client, db_session):
    token = "readonly-viewer-token"
    viewer = User(token_hash=digest_token(token), role="viewer")
    rule = AlertRule(
        name="全局规则",
        rule_type="keyword",
        severity="high",
        config={"keywords": ["测试"]},
    )
    db_session.add_all([viewer, rule])
    await db_session.commit()

    response = await api_client.put(
        f"/api/v1/alerts/rules/{rule.id}?is_enabled=false",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 403
