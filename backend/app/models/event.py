"""事件、成员、指标快照与时间线模型。

Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class PublicOpinionEvent(Base):
    """由相关帖子归并形成的舆情事件。"""

    __tablename__ = "public_opinion_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=True)
    status = Column(String(20), default="active", nullable=False)
    handling_status = Column(String(20), default="unassigned", nullable=False)
    risk_level = Column(String(20), default="none", nullable=False)
    college_relevance = Column(Float, default=0)
    heat_score = Column(Float, default=0)
    burst_score = Column(Float, default=0)
    controversy_score = Column(Float, default=0)
    participant_count = Column(Integer, default=0)
    first_seen_at = Column(DateTime, nullable=False)
    last_activity_at = Column(DateTime, nullable=False)
    is_manually_locked = Column(Boolean, default=False)
    owner_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    members = relationship(
        "EventMember",
        back_populates="event",
        cascade="all, delete-orphan",
    )
    metric_snapshots = relationship(
        "EventMetricSnapshot",
        back_populates="event",
        cascade="all, delete-orphan",
    )
    timeline_nodes = relationship(
        "EventTimelineNode",
        back_populates="event",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_events_activity", "status", "last_activity_at"),
        Index("idx_events_risk", "risk_level", "college_relevance"),
    )


class EventMember(Base):
    """事件与原始帖子之间的可解释关联。"""

    __tablename__ = "event_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(
        Integer,
        ForeignKey("public_opinion_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False)
    similarity = Column(Float, nullable=False)
    reason = Column(String(500), nullable=False)
    merge_source = Column(String(20), default="algorithm", nullable=False)
    is_confirmed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.now)

    event = relationship("PublicOpinionEvent", back_populates="members")
    post = relationship("Post", lazy="selectin")

    __table_args__ = (
        UniqueConstraint("post_id", name="uq_event_member_post"),
        Index("idx_event_members_event", "event_id", "created_at"),
    )


class EventMetricSnapshot(Base):
    """事件在固定时间点的指标快照。"""

    __tablename__ = "event_metric_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(
        Integer,
        ForeignKey("public_opinion_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    snapshot_at = Column(DateTime, nullable=False)
    post_count = Column(Integer, default=0)
    comment_count = Column(Integer, default=0)
    heat_score = Column(Float, default=0)
    burst_score = Column(Float, default=0)
    controversy_score = Column(Float, default=0)
    risk_score = Column(Float, default=0)
    college_relevance = Column(Float, default=0)
    sentiment_distribution = Column(JSON, nullable=True)

    event = relationship("PublicOpinionEvent", back_populates="metric_snapshots")

    __table_args__ = (
        Index("idx_event_metrics_time", "event_id", "snapshot_at"),
    )


class EventTimelineNode(Base):
    """事件演进中的关键节点及其证据引用。"""

    __tablename__ = "event_timeline_nodes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(
        Integer,
        ForeignKey("public_opinion_events.id", ondelete="CASCADE"),
        nullable=False,
    )
    occurred_at = Column(DateTime, nullable=False)
    node_type = Column(String(30), nullable=False)
    title = Column(String(200), nullable=False)
    summary = Column(Text, nullable=True)
    metric_changes = Column(JSON, nullable=True)
    evidence = Column(JSON, nullable=True)
    is_manually_edited = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.now)

    event = relationship("PublicOpinionEvent", back_populates="timeline_nodes")

    __table_args__ = (
        Index("idx_event_timeline_time", "event_id", "occurred_at"),
    )
