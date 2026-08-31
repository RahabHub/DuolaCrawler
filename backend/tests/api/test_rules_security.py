"""用户监测规则的权限与数据生命周期测试。

Author: Rahab
"""

from sqlalchemy import select

from app.models.monitor import RuleMatchRecord, UserMonitorRule
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_non_admin_cannot_list_all_users_active_rules(
    api_client,
    db_session,
):
    token = "viewer-rules-token"
    viewer = User(
        token_hash=digest_token(token),
        token_prefix="viewer-r...",
        role="viewer",
    )
    owner = User(
        token_hash=digest_token("other-owner-token"),
        token_prefix="other-ow...",
        role="analyst",
    )
    db_session.add_all([viewer, owner])
    await db_session.flush()
    db_session.add(UserMonitorRule(
        user_id=owner.id,
        name="内部监测规则",
        keywords=["测试"],
    ))
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/rules/active/all",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "需要管理员权限"


async def test_deleting_owned_rule_removes_its_match_history(
    api_client,
    db_session,
):
    token = "rule-owner-token"
    owner = User(
        token_hash=digest_token(token),
        token_prefix="rule-own...",
        role="analyst",
    )
    db_session.add(owner)
    await db_session.flush()
    rule = UserMonitorRule(user_id=owner.id, name="待删除规则")
    db_session.add(rule)
    await db_session.flush()
    db_session.add(RuleMatchRecord(rule_id=rule.id))
    await db_session.commit()

    response = await api_client.delete(
        f"/api/v1/rules/{rule.id}",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    result = await db_session.execute(select(RuleMatchRecord))
    assert result.scalars().all() == []


async def test_rule_update_persists_changes_and_allows_clearing_fields(
    api_client,
    db_session,
):
    token = "rule-edit-owner"
    owner = User(token_hash=digest_token(token), role="analyst")
    db_session.add(owner)
    await db_session.flush()
    rule = UserMonitorRule(
        user_id=owner.id,
        name="原规则",
        description="旧描述",
        keywords=["旧词"],
        semantic_rule="旧目的",
        severity="medium",
    )
    db_session.add(rule)
    await db_session.commit()

    response = await api_client.put(
        f"/api/v1/rules/{rule.id}",
        params={
            "name": "新规则",
            "description": "",
            "keywords": "军训, 性别",
            "semantic_rule": "",
            "severity": "high",
        },
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    assert response.json()["data"] == {
        "id": rule.id,
        "name": "新规则",
        "description": None,
        "keywords": ["军训", "性别"],
        "semantic_rule": None,
        "severity": "high",
        "is_enabled": True,
    }
    await db_session.refresh(rule)
    assert rule.description is None
    assert rule.semantic_rule is None
    assert rule.keywords == ["军训", "性别"]
