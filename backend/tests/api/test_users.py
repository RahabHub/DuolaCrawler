"""用户认证与管理接口测试。

Author: Rahab
"""

from sqlalchemy import select

from app.api.routes.users import seed_admin
from app.models.user import User
from app.services.auth_tokens import digest_token


async def test_hashed_token_authenticates_current_user(api_client, db_session):
    token = "viewer-secret-token"
    user = User(
        token=None,
        token_hash=digest_token(token),
        token_prefix="viewer-s...",
        nickname="测试用户",
        role="viewer",
    )
    db_session.add(user)
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/users/me",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    assert response.json()["data"]["id"] == user.id


async def test_legacy_token_is_upgraded_after_successful_authentication(
    api_client,
    db_session,
):
    token = "legacy-plaintext-token"
    user = User(token=token, nickname="旧用户", role="viewer")
    db_session.add(user)
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/users/me",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    await db_session.refresh(user)
    assert user.token is None
    assert user.token_hash == digest_token(token)


async def test_user_list_never_returns_login_credentials(api_client, db_session):
    admin_token = "admin-secret-token"
    admin = User(
        token=None,
        token_hash=digest_token(admin_token),
        token_prefix="admin-se...",
        nickname="管理员",
        role="admin",
    )
    user = User(
        token="legacy-user-token",
        token_prefix="legacy-u...",
        nickname="普通用户",
        role="viewer",
    )
    db_session.add_all([admin, user])
    await db_session.commit()

    response = await api_client.get(
        "/api/v1/users/list",
        headers={"X-Auth-Token": admin_token},
    )

    assert response.status_code == 200
    for item in response.json()["data"]:
        assert "token" not in item
        assert item["token_preview"]


async def test_create_user_returns_token_once_and_stores_only_digest(
    api_client,
    db_session,
):
    admin_token = "admin-create-user-token"
    admin = User(
        token_hash=digest_token(admin_token),
        token_prefix="admin-cr...",
        role="admin",
    )
    db_session.add(admin)
    await db_session.commit()

    response = await api_client.post(
        "/api/v1/users/create?role=analyst",
        headers={"X-Auth-Token": admin_token},
    )

    assert response.status_code == 200
    payload = response.json()["data"]
    created = await db_session.get(User, payload["id"])
    assert created is not None
    assert created.token is None
    assert created.token_hash == digest_token(payload["token"])
    assert created.token_prefix == f"{payload['token'][:8]}..."
    assert created.role == "analyst"


async def test_create_user_rejects_unknown_role(api_client, db_session):
    admin_token = "admin-invalid-role-token"
    db_session.add(User(
        token_hash=digest_token(admin_token),
        token_prefix="admin-in...",
        role="admin",
    ))
    await db_session.commit()

    response = await api_client.post(
        "/api/v1/users/create?role=superuser",
        headers={"X-Auth-Token": admin_token},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "不支持的用户角色"


async def test_seed_admin_creates_admin_when_only_regular_users_exist(db_session):
    db_session.add(User(
        token_hash=digest_token("existing-viewer-token"),
        token_prefix="existing...",
        role="viewer",
    ))
    await db_session.commit()

    created_token = await seed_admin(db_session)

    result = await db_session.execute(select(User).where(User.role == "admin"))
    admin = result.scalar_one()
    assert created_token is not None
    assert admin.token is None
    assert admin.token_hash == digest_token(created_token)
    assert admin.email is None


async def test_login_endpoint_accepts_hashed_token(api_client, db_session):
    token = "login-endpoint-secret"
    user = User(
        token_hash=digest_token(token),
        token_prefix="login-en...",
        nickname="分析员",
        role="analyst",
    )
    db_session.add(user)
    await db_session.commit()

    response = await api_client.post(
        "/api/v1/auth/login",
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    assert response.json()["data"]["role"] == "analyst"


async def test_current_user_updates_independent_report_subscriptions(
    api_client,
    db_session,
):
    token = "report-preferences-token"
    user = User(
        token_hash=digest_token(token),
        token_prefix="report-p...",
        nickname="值班员",
        role="analyst",
    )
    db_session.add(user)
    await db_session.commit()

    response = await api_client.put(
        "/api/v1/users/update",
        params={
            "daily_report_enabled": "false",
            "weekly_report_enabled": "true",
            "monthly_report_enabled": "false",
        },
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 200
    assert response.json()["data"] == {
        "id": user.id,
        "nickname": "值班员",
        "email": None,
        "role": "analyst",
        "daily_report_enabled": False,
        "weekly_report_enabled": True,
        "monthly_report_enabled": False,
    }
    await db_session.refresh(user)
    assert user.daily_report_enabled is False
    assert user.weekly_report_enabled is True
    assert user.monthly_report_enabled is False

    me_response = await api_client.get(
        "/api/v1/users/me",
        headers={"X-Auth-Token": token},
    )
    assert me_response.json()["data"]["daily_report_enabled"] is False
    assert me_response.json()["data"]["weekly_report_enabled"] is True
    assert me_response.json()["data"]["monthly_report_enabled"] is False
