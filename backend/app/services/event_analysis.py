"""事件级舆情归并与可解释指标算法。

算法只依赖本地数据，输出可追溯的热度、突发、争议、参与、学院关联
和风险分数；复杂总结仍交由已配置的语言模型完成。

Author: Rahab
"""

import math
import re
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

import jieba

_ALIASES = {
    "信科院": "信息科学学院",
    "计算机院": "信息科学学院",
    "北语": "北京语言大学",
}
_STOP_WORDS = {
    "一个", "这个", "那个", "我们", "你们", "他们", "通知", "一下",
    "请问", "怎么", "什么", "有没有", "已经", "还是", "就是",
}
_RISK_SCORES = {
    "none": 0.0,
    "low": 0.25,
    "medium": 0.5,
    "high": 0.75,
    "critical": 1.0,
}
_ORGANIZATION_ALIASES = {
    "信息科学学院": ("信息科学学院", "信科院", "计算机院"),
    "北京语言大学": ("北京语言大学", "北语"),
    "学校后勤": ("后勤", "后勤处", "后勤服务集团"),
    "学生工作部门": ("学工", "学工部", "学生处"),
}


def _normalize_text(value: str) -> str:
    text = value.lower()
    for alias, canonical in _ALIASES.items():
        text = text.replace(alias, canonical)
    return re.sub(r"[^\u4e00-\u9fff0-9a-z]+", "", text)


def _features(value: str) -> set[str]:
    normalized = _normalize_text(value)
    words = {
        word.strip()
        for word in jieba.cut(normalized)
        if len(word.strip()) >= 2 and word.strip() not in _STOP_WORDS
    }
    bigrams = {
        f"#{normalized[index:index + 2]}"
        for index in range(max(0, len(normalized) - 1))
    }
    return words | bigrams


def text_similarity(left: str, right: str) -> float:
    """用归一化词元与中文字对计算稳定的 Jaccard 相似度。"""
    left_features = _features(left)
    right_features = _features(right)
    if not left_features or not right_features:
        return 0.0
    return len(left_features & right_features) / len(
        left_features | right_features
    )


def _interaction_volume(post: Any) -> float:
    return (
        max(float(getattr(post, "hot", 0) or 0), 0)
        + max(float(getattr(post, "commentsum", 0) or 0), 0) * 3
        + max(float(getattr(post, "zansum", 0) or 0), 0) * 1.2
        + max(float(getattr(post, "sharenum", 0) or 0), 0) * 4
    )


def calculate_event_metrics(
    posts: Sequence[Any],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """计算事件的可解释综合指标，分数除突发度外均归一化到 0–1。"""
    current = now or datetime.now()
    if not posts:
        return {
            "heat_score": 0.0,
            "burst_score": 0.0,
            "controversy_score": 0.0,
            "college_relevance": 0.0,
            "risk_score": 0.0,
            "participant_count": 0,
            "sentiment_distribution": {},
        }

    volumes = [_interaction_volume(post) for post in posts]
    recent_volume = sum(
        volume for post, volume in zip(posts, volumes)
        if getattr(post, "createtime", current) >= current - timedelta(hours=6)
    )
    baseline_volume = sum(
        volume for post, volume in zip(posts, volumes)
        if current - timedelta(hours=48)
        <= getattr(post, "createtime", current)
        < current - timedelta(hours=6)
    )
    recent_rate = recent_volume / 6
    baseline_rate = baseline_volume / 42
    burst_score = min(10.0, (recent_rate + 1) / (baseline_rate + 1))

    sentiments = Counter(
        getattr(post, "sentiment_label", "unknown") or "unknown"
        for post in posts
    )
    total = len(posts)
    probabilities = [count / total for count in sentiments.values()]
    entropy = -sum(p * math.log(p) for p in probabilities if p > 0)
    normalized_entropy = (
        entropy / math.log(len(probabilities)) if len(probabilities) > 1 else 0.0
    )
    positive = sentiments.get("positive", 0)
    negative = sentiments.get("negative", 0) + sentiments.get("urgent", 0)
    polarization = (
        2 * min(positive, negative) / (positive + negative)
        if positive + negative else 0.0
    )

    risk_score = max(
        _RISK_SCORES.get(getattr(post, "risk_level", "none"), 0.0)
        for post in posts
    )
    college_count = sum(
        bool(getattr(post, "is_xinke_relevant", False)) for post in posts
    )
    participants = {
        getattr(post, "user_id", None)
        for post in posts
        if getattr(post, "user_id", None) is not None
    }

    return {
        "heat_score": round(math.log1p(sum(volumes)), 4),
        "burst_score": round(burst_score, 4),
        "controversy_score": round(
            min(1.0, normalized_entropy * 0.65 + polarization * 0.35),
            4,
        ),
        "college_relevance": college_count / total,
        "risk_score": risk_score,
        "participant_count": len(participants),
        "sentiment_distribution": dict(sentiments),
    }


def analyze_event_structure(posts: Sequence[Any]) -> dict[str, Any]:
    """提取事件实体、话题来源和按时间排序的扩散路径。"""
    ordered_posts = sorted(
        posts,
        key=lambda post: getattr(post, "createtime", datetime.min),
    )
    entity_counts: Counter[str] = Counter()
    source_stats: dict[str, dict[str, float | int | str]] = {}
    propagation_path = []
    previous_interaction = 0.0

    for index, post in enumerate(ordered_posts):
        content = getattr(post, "name", "") or ""
        for canonical, aliases in _ORGANIZATION_ALIASES.items():
            if any(alias in content for alias in aliases):
                entity_counts[canonical] += 1

        source = getattr(post, "topic_name", None) or "普通帖子"
        interaction = _interaction_volume(post)
        source_item = source_stats.setdefault(
            source,
            {"source": source, "post_count": 0, "interaction": 0.0},
        )
        source_item["post_count"] = int(source_item["post_count"]) + 1
        source_item["interaction"] = round(
            float(source_item["interaction"]) + interaction,
            2,
        )

        risk_level = getattr(post, "risk_level", "none") or "none"
        if index == 0:
            phase = "origin"
        elif risk_level in {"high", "critical"} or interaction >= max(
            30.0,
            previous_interaction * 2,
        ):
            phase = "escalation"
        else:
            phase = "amplification"
        occurred_at = getattr(post, "createtime", None)
        propagation_path.append({
            "post_id": getattr(post, "id", None),
            "occurred_at": occurred_at.isoformat() if occurred_at else None,
            "source": source,
            "phase": phase,
            "interaction": round(interaction, 2),
            "risk_level": risk_level,
        })
        previous_interaction = max(previous_interaction, interaction)

    entities = [
        {"name": name, "type": "organization", "mentions": mentions}
        for name, mentions in sorted(
            entity_counts.items(),
            key=lambda item: (-item[1], item[0]),
        )
    ]
    sources = sorted(
        source_stats.values(),
        key=lambda item: (-float(item["interaction"]), str(item["source"])),
    )
    return {
        "entities": entities,
        "source_distribution": sources,
        "propagation_path": propagation_path[:20],
    }
