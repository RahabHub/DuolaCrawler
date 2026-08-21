"""事件级告警、变化记录与处置状态模型。

Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from app.database import Base


class EventAlert(Base):
    """一个舆情事件对应的一条稳定告警。"""

    __tablename__ = "event_alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(
        Integer,
        ForeignKey("public_opinion_events.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    fingerprint = Column(String(64), nullable=False, unique=True)
    severity = Column(String(20), nullable=False)
    risk_score = Column(Float, nullable=False)
    status = Column(String(20), nullable=False, default="new")
    evidence_post_ids = Column(JSON, nullable=False, default=list)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    first_triggered_at = Column(DateTime, nullable=False)
    last_updated_at = Column(DateTime, nullable=False)
    last_notified_at = Column(DateTime, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    resolution_note = Column(Text, nullable=True)
    suppression_reason = Column(String(200), nullable=True)

    event = relationship("PublicOpinionEvent", lazy="selectin")
    owner = relationship("User", lazy="selectin")
    changes = relationship(
        "EventAlertChange",
        back_populates="alert",
        cascade="all, delete-orphan",
        order_by="EventAlertChange.created_at",
    )

    __table_args__ = (
        Index("idx_event_alert_status", "status", "severity", "last_updated_at"),
        Index("idx_event_alert_owner", "owner_user_id", "status"),
    )


class EventAlertChange(Base):
    """事件告警的证据、分数、级别和处置变化。"""

    __tablename__ = "event_alert_changes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_alert_id = Column(
        Integer,
        ForeignKey("event_alerts.id", ondelete="CASCADE"),
        nullable=False,
    )
    change_type = Column(String(30), nullable=False)
    previous_severity = Column(String(20), nullable=True)
    current_severity = Column(String(20), nullable=True)
    previous_score = Column(Float, nullable=True)
    current_score = Column(Float, nullable=True)
    evidence_added = Column(JSON, nullable=True)
    changed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    note = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.now)

    alert = relationship("EventAlert", back_populates="changes")

    __table_args__ = (
        Index("idx_event_alert_change_time", "event_alert_id", "created_at"),
    )
