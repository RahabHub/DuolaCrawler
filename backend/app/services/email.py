"""
邮件发送服务。
使用 SMTP 发送告警通知和报告。
Author: Rahab
"""

import logging
import smtplib
from html import escape
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import Header
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


async def send_email(
    to_email: str,
    subject: str,
    body_html: str,
    body_text: Optional[str] = None,
) -> bool:
    """通过 SSL SMTP 连接发送邮件，返回发送结果。"""
    # 构建邮件
    msg = MIMEMultipart("alternative")
    msg["Subject"] = Header(subject, "utf-8")
    msg["From"] = settings.SMTP_USER
    msg["To"] = to_email

    if body_text:
        msg.attach(MIMEText(body_text, "plain", "utf-8"))
    msg.attach(MIMEText(body_html, "html", "utf-8"))

    try:
        # SSL 直连
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            smtp.sendmail(settings.SMTP_USER, to_email, msg.as_string())
        logger.info(f"邮件已发送: {to_email} — {subject}")
        return True
    except Exception as e:
        logger.error(f"邮件发送失败 ({to_email}): {e}")
        return False


def build_alert_email_html(
    alert_title: str,
    severity: str,
    severity_label: str,
    post_content: str,
    post_nickname: str,
    post_time: str,
    post_id: int,
    reason: str,
) -> str:
    """生成告警邮件的 HTML 内容。"""
    severity_colors = {
        "critical": "#e74c3c",
        "high": "#e67e22",
        "medium": "#f1c40f",
        "low": "#3498db",
    }
    color = severity_colors.get(severity, "#999")
    safe_title = escape(alert_title)
    safe_severity_label = escape(severity_label)
    safe_nickname = escape(post_nickname)
    safe_time = escape(post_time)
    safe_reason = escape(reason)
    safe_content = escape(post_content[:500])
    frontend_base_url = escape(settings.FRONTEND_BASE_URL.rstrip("/"), quote=True)

    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
        <div style="background: {color}; padding: 16px; border-radius: 8px 8px 0 0;">
            <h2 style="color: white; margin: 0;">[{safe_severity_label}] {safe_title}</h2>
        </div>
        <div style="border: 1px solid #ddd; padding: 20px; border-radius: 0 0 8px 8px;">
            <p><strong>发帖人:</strong> {safe_nickname}</p>
            <p><strong>发帖时间:</strong> {safe_time}</p>
            <p><strong>风险说明:</strong> {safe_reason}</p>
            <div style="background: #f5f5f5; padding: 12px; border-radius: 4px; margin: 12px 0;">
                <p style="white-space: pre-wrap; margin: 0;">{safe_content}</p>
            </div>
            <a href="{frontend_base_url}/posts/{post_id}"
               style="display: inline-block; background: {color}; color: white;
                      padding: 8px 16px; text-decoration: none; border-radius: 4px;">
                查看详情
            </a>
            <hr style="margin: 20px 0; border: none; border-top: 1px solid #eee;">
            <p style="color: #999; font-size: 12px;">
                此邮件由哆啦校圈舆情监测系统自动发送。如需调整告警规则，请登录管理后台。
            </p>
        </div>
    </div>
    """


def build_alert_digest_email_html(items: list[dict]) -> str:
    """生成一封包含多条事件证据的告警摘要邮件。"""
    rows = []
    frontend_base_url = escape(settings.FRONTEND_BASE_URL.rstrip("/"), quote=True)
    for item in items:
        severity = escape(item.get("severity_label", "关注"))
        title = escape(item.get("title", "未命名告警"))
        content = escape(item.get("content", "")[:300])
        reason = escape(item.get("reason", ""))
        post_id = int(item.get("post_id", 0) or 0)
        rows.append(f"""
        <section style="border-top:1px solid #dbe4e8;padding:16px 0;">
            <p style="margin:0 0 6px;color:#607586;font-size:12px;">{severity}</p>
            <h3 style="margin:0 0 8px;color:#172b3a;">{title}</h3>
            <p style="margin:0 0 8px;color:#405565;">{reason}</p>
            <p style="margin:0 0 10px;padding:10px;background:#f3f6f7;white-space:pre-wrap;">{content}</p>
            <a href="{frontend_base_url}/posts/{post_id}" style="color:#087e8b;">查看原帖证据</a>
        </section>
        """)

    return f"""
    <div style="font-family:Arial,sans-serif;max-width:680px;margin:0 auto;">
        <header style="padding:18px 20px;background:#112b3d;color:white;">
            <p style="margin:0 0 4px;font-size:12px;color:#a9bdc9;">信息科学学院 · 舆情研判台</p>
            <h2 style="margin:0;">舆情风险摘要（{len(items)} 条）</h2>
        </header>
        <main style="padding:0 20px;border:1px solid #dbe4e8;border-top:0;">
            {''.join(rows)}
        </main>
    </div>
    """


def build_event_alert_digest_email_html(
    items: list[dict],
    *,
    frontend_base_url: str,
) -> str:
    """生成按事件聚合的告警摘要，所有外部文本均安全转义。"""
    rows = []
    safe_base_url = escape(frontend_base_url.rstrip("/"), quote=True)
    for item in items:
        event_id = int(item["event_id"])
        title = escape(item.get("title", "未命名事件"))
        summary = escape(item.get("summary", "") or "暂无摘要")
        severity = escape(item.get("severity_label", "关注"))
        evidence_count = int(item.get("evidence_count", 0) or 0)
        rows.append(f"""
        <section style="border-top:1px solid #dbe4e8;padding:16px 0;">
            <p style="margin:0 0 6px;color:#607586;font-size:12px;">{severity} · {evidence_count} 条证据</p>
            <h3 style="margin:0 0 8px;color:#172b3a;">{title}</h3>
            <p style="margin:0 0 10px;color:#405565;">{summary}</p>
            <a href="{safe_base_url}/events/{event_id}" style="color:#087e8b;">查看事件时间线与证据</a>
        </section>
        """)
    return f"""
    <div style="font-family:Arial,sans-serif;max-width:680px;margin:0 auto;">
        <header style="padding:18px 20px;background:#112b3d;color:white;">
            <p style="margin:0 0 4px;font-size:12px;color:#a9bdc9;">信息科学学院 · 舆情研判台</p>
            <h2 style="margin:0;">事件级舆情摘要（{len(items)} 个事件）</h2>
        </header>
        <main style="padding:0 20px;border:1px solid #dbe4e8;border-top:0;">
            {''.join(rows)}
        </main>
    </div>
    """
