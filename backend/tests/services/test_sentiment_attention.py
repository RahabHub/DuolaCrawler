"""舆情关注度兜底规则测试。"""

from types import SimpleNamespace

from app.services.sentiment import apply_public_opinion_floor


def test_gender_conflict_with_unusual_interaction_is_high_attention():
    post = SimpleNamespace(
        name="女性独立，军训拉歌不像样，为什么非要用大姑娘来表现女生不如男生？",
        hot=4047,
        commentsum=18,
        zansum=35,
        sharenum=18,
    )

    result = apply_public_opinion_floor(
        post,
        {
            "severity": "none",
            "categories": ["normal"],
            "summary": "",
        },
        sentiment="negative",
    )

    assert result["severity"] == "high"
    assert "gender_conflict" in result["categories"]
    assert "normal" not in result["categories"]
    assert "讨论" in result["summary"]
