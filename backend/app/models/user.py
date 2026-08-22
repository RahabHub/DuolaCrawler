"""
用户与对话记忆模型。
Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    """
    系统用户。
    通过管理员生成的一次性邀请 token 登录，无需密码。
    用户登录后填写邮箱，并独立管理报告邮件订阅。
    """

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token = Column(
        String(64), unique=True, nullable=True, index=True,
        comment="迁移期间兼容的旧登录凭证",
    )
    token_hash = Column(
        String(64), unique=True, nullable=True, index=True,
        comment="登录凭证 SHA-256 摘要",
    )
    token_prefix = Column(
        String(16), nullable=True,
        comment="管理员识别凭证所用的非敏感前缀",
    )
    nickname = Column(String(100), nullable=True, comment="用户自设昵称")
    email = Column(String(200), nullable=True, comment="接收告警的邮箱")
    daily_report_enabled = Column(
        Boolean,
        default=True,
        server_default="1",
        nullable=False,
        comment="是否接收日报邮件",
    )
    weekly_report_enabled = Column(
        Boolean,
        default=True,
        server_default="1",
        nullable=False,
        comment="是否接收周报邮件",
    )
    monthly_report_enabled = Column(
        Boolean,
        default=True,
        server_default="1",
        nullable=False,
        comment="是否接收月报邮件",
    )
    role = Column(
        String(20),
        default="viewer",
        comment="admin / analyst / viewer",
    )
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, nullable=True, comment="创建者 (管理员) user id")
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    conversations = relationship(
        "Conversation",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Conversation(Base):
    """AI Agent 对话会话。"""

    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_id = Column(
        Integer,
        ForeignKey("public_opinion_events.id", ondelete="SET NULL"),
        nullable=True,
        comment="会话持续跟踪的事件 ID",
    )
    title = Column(String(200), nullable=True, comment="自动生成的对话标题")
    context_summary = Column(
        Text,
        nullable=True,
        comment="超出模型窗口的旧消息压缩记忆",
    )
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    user = relationship("User", back_populates="conversations")
    messages = relationship(
        "ConversationMessage", back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.created_at",
    )

    __table_args__ = (
        Index("idx_conv_user", "user_id", "updated_at"),
        Index("idx_conv_event", "event_id", "updated_at"),
    )


class ConversationMessage(Base):
    """对话中的单条消息。"""

    __tablename__ = "conversation_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(
        Integer,
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role = Column(String(20), nullable=False, comment="user / assistant")
    content = Column(Text, nullable=False)
    extra_data = Column(JSON, nullable=True, comment="引用证据等结构化消息信息")
    created_at = Column(DateTime, default=datetime.now)

    conversation = relationship("Conversation", back_populates="messages")

    __table_args__ = (Index("idx_msg_conv", "conversation_id", "created_at"),)
