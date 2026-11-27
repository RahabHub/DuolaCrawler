"""
帖子、评论、图片、话题相关 ORM 模型。
Author: Rahab
"""

from datetime import datetime

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Float,
    Boolean,
    JSON,
)
from sqlalchemy.orm import relationship

from app.database import Base


class Topic(Base):
    """话题分类 (校招、投稿、求助、闲置等 15 个)。"""

    __tablename__ = "topics"

    id = Column(Integer, primary_key=True, comment="哆啦校圈原始话题 ID")
    name = Column(String(50), nullable=False, comment="话题名称")
    order = Column(Integer, default=0, comment="排序权重")
    post_count = Column(Integer, default=0, comment="缓存帖子数")


class Post(Base):
    """
    帖子主表。
    存储全校所有帖子。信科院相关帖子通过 is_xinke_relevant 标记分层。
    AI 分析结果去正规化到本表以减少看板查询的 JOIN 次数。
    """

    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, comment="哆啦校圈原始 post id")
    user_id = Column(Integer, nullable=False, comment="发帖人用户 ID (匿名)")
    name = Column(Text, nullable=False, comment="解密后的标题+正文")
    topic_id = Column(Integer, ForeignKey("topics.id"), nullable=True)
    topic_name = Column(String(50), nullable=True, comment="话题名称 (冗余)")

    # 时间
    createtime = Column(DateTime, nullable=False, comment="帖子创建时间")
    updatetime = Column(DateTime, nullable=True, comment="帖子更新时间")

    # 热度指标
    hot = Column(Float, default=0, comment="热度分")
    commentsum = Column(Integer, default=0, comment="评论数")
    remote_comment_count = Column(
        Integer,
        nullable=True,
        comment="最近一次从上游观测到的评论总数",
    )
    comments_last_checked_at = Column(
        DateTime,
        nullable=True,
        comment="最近一次增量检查评论的时间",
    )
    comments_last_reconciled_at = Column(
        DateTime,
        nullable=True,
        comment="最近一次确认本地评论数量一致的时间",
    )
    comment_structure_cursor = Column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
        comment="历史评论关系补齐所用的上游分页游标",
    )
    comment_structure_synced_at = Column(
        DateTime,
        nullable=True,
        comment="最近一次完整补齐评论关系的时间",
    )
    zansum = Column(Integer, default=0, comment="点赞数")
    sharenum = Column(Integer, default=0, comment="分享数")

    # 发帖人信息 (去正规化，匿名论坛无真实身份)
    nickname = Column(String(100), nullable=True, comment="发帖人昵称")
    avatar_url = Column(String(500), nullable=True)
    user_level = Column(Integer, default=0)
    user_gender = Column(Integer, default=0, comment="0未知 1男 2女")

    # 图片
    images = Column(JSON, nullable=True, comment="原始图片 URL 列表")
    local_images = Column(JSON, nullable=True, comment="本地图片路径列表")

    # ========== 信科院相关标记 ==========
    is_xinke_relevant = Column(
        Boolean, default=False, comment="是否与信科院相关 (关键词或 LLM 判定)"
    )
    xinke_match_keywords = Column(
        JSON, nullable=True, comment="命中的信科院关键词列表"
    )
    xinke_match_method = Column(
        String(20), nullable=True, comment="判定方式: keyword / llm / both"
    )

    # ========== AI 分析结果 ==========
    sentiment_label = Column(
        String(20), default="unknown",
        comment="情感标签: positive/negative/neutral/urgent/unknown"
    )
    sentiment_score = Column(Float, nullable=True, comment="置信度 0.0-1.0")
    risk_confidence = Column(Float, nullable=True, comment="风险分类置信度，与情感置信度独立")
    risk_level = Column(
        String(20), default="none",
        comment="风险等级: critical/high/medium/low/none"
    )
    risk_categories = Column(
        JSON, nullable=True, comment="风险类别列表"
    )
    risk_summary = Column(String(200), nullable=True, comment="LLM 风险简述")
    ai_analyzed_at = Column(DateTime, nullable=True, comment="AI 分析完成时间")

    # ========== 元数据 ==========
    first_crawled_at = Column(DateTime, default=datetime.now)
    last_updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)
    is_deleted = Column(Boolean, default=False, comment="软删除标记")

    # 关系
    topic = relationship("Topic", lazy="selectin")
    comments = relationship(
        "Comment", back_populates="post", lazy="selectin",
        order_by="Comment.createtime"
    )

    __table_args__ = (
        Index("idx_posts_createtime", "createtime"),
        Index("idx_posts_topic_id", "topic_id"),
        Index("idx_posts_sentiment", "sentiment_label"),
        Index("idx_posts_risk_level", "risk_level"),
        Index("idx_posts_hot", "hot"),
        Index("idx_posts_xinke", "is_xinke_relevant"),
        Index("idx_posts_ai_analyzed", "ai_analyzed_at"),
        Index("idx_posts_createtime_xinke", "createtime", "is_xinke_relevant"),
    )


class Comment(Base):
    """评论表。评论内容为明文。"""

    __tablename__ = "comments"

    id = Column(Integer, primary_key=True, comment="哆啦校圈原始 comment id")
    post_id = Column(Integer, ForeignKey("posts.id"), nullable=False)
    user_id = Column(Integer, nullable=True)
    name = Column(Text, nullable=False, comment="评论内容 (明文)")
    username = Column(String(100), nullable=True, comment="评论人昵称")
    root_comment_id = Column(
        Integer,
        nullable=True,
        comment="回复所属的一级评论 ID；一级评论为空",
    )
    reply_to_user_id = Column(
        Integer,
        nullable=True,
        comment="被直接回复的上游用户 ID",
    )
    reply_to_username = Column(
        String(100),
        nullable=True,
        comment="被直接回复者昵称",
    )
    zan = Column(Integer, default=0, comment="点赞数")
    createtime = Column(DateTime, nullable=True)

    sentiment_label = Column(String(20), default="unknown")
    sentiment_score = Column(Float, nullable=True)
    risk_level = Column(String(20), default="none")
    first_crawled_at = Column(DateTime, default=datetime.now)

    post = relationship("Post", back_populates="comments")

    __table_args__ = (
        Index("idx_comments_post_id", "post_id"),
        Index("idx_comments_createtime", "createtime"),
        Index("idx_comments_thread", "post_id", "root_comment_id"),
    )


class HotRankingSnapshot(Base):
    """热榜快照，记录每次抓取时的 Top10 排行状态。"""

    __tablename__ = "hot_ranking_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    rank_position = Column(Integer, nullable=False, comment="排名 1-10")
    post_id = Column(Integer, nullable=True, comment="帖子 ID (可能不在本地库中)")
    post_title = Column(String(500), nullable=True)
    hot_score = Column(Float, nullable=True)
    ranking_type = Column(
        String(20), nullable=False, comment="realtime / history"
    )
    snapshot_time = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_snapshot_time", "snapshot_time"),
        Index("idx_snapshot_type", "ranking_type"),
    )
