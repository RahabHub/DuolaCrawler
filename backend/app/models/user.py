"""
用户与对话记忆模型。
Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Column, DateTime, ForeignKey, Index, Integer, String, Text, Boolean,
)
from sqlalchemy.orm import relationship

from app.database import Base


class User(Base):
    """
    系统用户。
    通过管理员生成的一次性邀请 token 登录，无需密码。
    用户登录后填写邮箱以接收告警通知。
    """

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    token = Column(String(64), unique=True, nullable=False, index=True, comment="登录凭证 (管理员生成)")
    nickname = Column(String(100), nullable=True, comment="用户自设昵称")
    email = Column(String(200), nullable=True, comment="接收告警的邮箱")
    role = Column(String(20), default="user", comment="admin / user")
    is_active = Column(Boolean, default=True)
    created_by = Column(Integer, nullable=True, comment="创建者 (管理员) user id")
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    conversations = relationship("Conversation", back_populates="user")


class Conversation(Base):
    """AI Agent 对话会话。"""

    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String(200), nullable=True, comment="自动生成的对话标题")
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    user = relationship("User", back_populates="conversations")
    messages = relationship(
        "ConversationMessage", back_populates="conversation",
        order_by="ConversationMessage.created_at",
    )

    __table_args__ = (Index("idx_conv_user", "user_id", "updated_at"),)


class ConversationMessage(Base):
    """对话中的单条消息。"""

    __tablename__ = "conversation_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    role = Column(String(20), nullable=False, comment="user / assistant")
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.now)

    conversation = relationship("Conversation", back_populates="messages")

    __table_args__ = (Index("idx_msg_conv", "conversation_id", "created_at"),)
