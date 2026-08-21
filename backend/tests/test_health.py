"""基础健康检查测试。

Author: Rahab
"""


async def test_health_endpoint(api_client):
    response = await api_client.get("/api/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["version"] == "0.1.0"
