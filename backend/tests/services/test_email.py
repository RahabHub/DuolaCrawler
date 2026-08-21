"""邮件内容安全测试。

Author: Rahab
"""

from app.config import settings
from app.services.email import build_alert_digest_email_html, build_alert_email_html


def test_alert_email_escapes_untrusted_post_content():
    payload = '<img src=x onerror="alert(1)">'

    html = build_alert_email_html(
        alert_title=payload,
        severity="high",
        severity_label="高",
        post_content=payload,
        post_nickname=payload,
        post_time="2026-08-16 12:00",
        post_id=1,
        reason=payload,
    )

    assert payload not in html
    assert "&lt;img" in html
    assert "onerror=&quot;alert(1)&quot;" in html


def test_alert_email_links_use_configured_frontend_origin(monkeypatch):
    monkeypatch.setattr(settings, "FRONTEND_BASE_URL", "https://duola.example")

    single_html = build_alert_email_html(
        alert_title="测试告警",
        severity="high",
        severity_label="高",
        post_content="测试内容",
        post_nickname="测试用户",
        post_time="2026-08-21 12:00",
        post_id=42,
        reason="测试原因",
    )
    digest_html = build_alert_digest_email_html([{
        "severity_label": "高",
        "title": "测试告警",
        "content": "测试内容",
        "reason": "测试原因",
        "post_id": 42,
    }])

    expected_url = 'href="https://duola.example/posts/42"'
    assert expected_url in single_html
    assert expected_url in digest_html
