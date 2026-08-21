"""登录凭证服务测试。

Author: Rahab
"""

from app.services.auth_tokens import digest_token, generate_token, token_preview


def test_token_digest_is_stable_and_does_not_contain_plaintext():
    token = "test-token-with-sufficient-entropy"

    digest = digest_token(token)

    assert digest == digest_token(token)
    assert token not in digest
    assert len(digest) == 64


def test_generated_tokens_are_distinct_and_long_enough():
    first = generate_token()
    second = generate_token()

    assert first != second
    assert len(first) >= 32
    assert len(second) >= 32


def test_token_preview_never_returns_the_complete_token():
    token = "0123456789abcdefghijklmnopqrstuvwxyz"

    preview = token_preview(token)

    assert preview == "01234567..."
    assert preview != token
