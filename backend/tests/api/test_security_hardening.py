"""应用边界与会话安全回归测试。

Author: Rahab
"""

from app.models.user import User
from app.services.auth_tokens import digest_token, token_preview


async def _create_user(db_session, token: str = "security-test-token") -> str:
    user = User(
        token_hash=digest_token(token),
        token_prefix=token_preview(token),
        role="viewer",
    )
    db_session.add(user)
    await db_session.commit()
    return token


async def test_internal_stats_require_authentication(api_client, db_session):
    token = await _create_user(db_session)

    anonymous = await api_client.get("/api/stats")
    authenticated = await api_client.get(
        "/api/stats",
        headers={"X-Auth-Token": token},
    )

    assert anonymous.status_code == 401
    assert authenticated.status_code == 200


async def test_login_moves_bearer_token_into_httponly_cookie(
    api_client,
    db_session,
):
    token = await _create_user(db_session)

    login = await api_client.post(
        "/api/v1/auth/login",
        headers={"X-Auth-Token": token},
    )
    cookie = login.headers.get("set-cookie", "")
    follow_up = await api_client.get("/api/v1/users/me")

    assert login.status_code == 200
    assert "duola_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert follow_up.status_code == 200


async def test_security_headers_are_present_on_every_response(api_client):
    response = await api_client.get("/api/health")

    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "default-src 'none'" in response.headers["content-security-policy"]


async def test_agent_rejects_oversized_messages(api_client, db_session):
    token = await _create_user(db_session)

    response = await api_client.post(
        "/api/v1/agent/chat",
        json={"message": "x" * 4001},
        headers={"X-Auth-Token": token},
    )

    assert response.status_code == 422
