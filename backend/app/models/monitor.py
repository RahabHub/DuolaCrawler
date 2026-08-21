"""
用户自定义监测规则与匹配记录。
Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Column, DateTime, ForeignKey, Index, Integer, String, Text, Boolean, JSON,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class UserMonitorRule(Base):
    """
    用户自定义舆情检测规则。
    每个用户可创建多条规则, 支持关键词过滤和 AI 语义检测。
    """

    __tablename__ = "user_monitor_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        comment="所属用户",
    )
    name = Column(String(100), nullable=False, comment="规则名称")
    description = Column(Text, nullable=True, comment="规则描述")
    keywords = Column(JSON, nullable=True, comment="关键词列表")
    semantic_rule = Column(Text, nullable=True, comment="AI 语义检测描述")
    severity = Column(String(20), default="medium", comment="critical/high/medium/low")
    is_enabled = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    matches = relationship(
        "RuleMatchRecord",
        back_populates="rule",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_umr_user", "user_id", "is_enabled"),
    )


class RuleMatchRecord(Base):
    """
    规则匹配记录。
    记录哪个规则匹配了哪个帖子, 以及 AI 判断结果。
    """

    __tablename__ = "rule_match_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rule_id = Column(
        Integer,
        ForeignKey("user_monitor_rules.id", ondelete="CASCADE"),
        nullable=False,
    )
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=True)
    matched_keywords = Column(JSON, nullable=True, comment="命中的关键词")
    ai_judgment = Column(JSON, nullable=True, comment="AI 判断结果 {risk, reason, level}")
    triggered_at = Column(DateTime, default=datetime.now)

    rule = relationship("UserMonitorRule", back_populates="matches")
    post = relationship("Post", lazy="selectin")

    __table_args__ = (
        Index("idx_rmr_rule", "rule_id", "triggered_at"),
        Index("idx_rmr_post", "post_id"),
        UniqueConstraint("rule_id", "post_id", name="uq_rule_match_post"),
    )
