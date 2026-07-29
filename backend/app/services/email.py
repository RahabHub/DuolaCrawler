"""
邮件发送服务。
使用 SMTP 发送告警通知和报告。
Author: Rahab
"""

import logging
import smtplib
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
    """
    异步发送邮件。
    使用 SSL 直连 465 端口 (网易 163 邮箱)。
    返回是否发送成功。
    """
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

    return f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
        <div style="background: {color}; padding: 16px; border-radius: 8px 8px 0 0;">
            <h2 style="color: white; margin: 0;">[{severity_label}] {alert_title}</h2>
        </div>
        <div style="border: 1px solid #ddd; padding: 20px; border-radius: 0 0 8px 8px;">
            <p><strong>发帖人:</strong> {post_nickname}</p>
            <p><strong>发帖时间:</strong> {post_time}</p>
            <p><strong>风险说明:</strong> {reason}</p>
            <div style="background: #f5f5f5; padding: 12px; border-radius: 4px; margin: 12px 0;">
                <p style="white-space: pre-wrap; margin: 0;">{post_content[:500]}</p>
            </div>
            <a href="http://localhost:5173/posts/{post_id}"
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
