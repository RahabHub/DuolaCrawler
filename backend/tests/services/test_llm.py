"""LLM 客户端边界测试。

Author: Rahab
"""

import pytest

from app.services import llm


def test_explicit_timeout_disables_layered_retries(monkeypatch):
    calls = 0
    options = {}

    class Completions:
        def create(self, **kwargs):
            nonlocal calls
            calls += 1
            raise TimeoutError("request timed out")

    class Client:
        chat = type("Chat", (), {"completions": Completions()})()

        def with_options(self, **kwargs):
            options.update(kwargs)
            return self

    monkeypatch.setattr(llm, "_get_client", lambda: Client())

    with pytest.raises(TimeoutError):
        llm._chat("system", "user", timeout=30.0)

    assert options == {"timeout": 30.0, "max_retries": 0}
    assert calls == 1
