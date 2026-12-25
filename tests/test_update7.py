"""Update 7: Groq HTTP 403 fix (explicit User-Agent) + gpt-oss payload."""

import io
import json
import urllib.request

from pdf_assistant import llm
from pdf_assistant.llm import Provider, chat_completion


def test_transport_sends_app_user_agent(monkeypatch):
    captured = {}

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=None):
        captured["headers"] = {k.lower(): v for k, v in request.headers.items()}
        return FakeResponse(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    result = llm._urllib_transport(
        "https://api.groq.com/openai/v1/chat/completions",
        {"model": "openai/gpt-oss-20b", "messages": []},
        {"Authorization": "Bearer test"},
        5.0,
    )
    assert result["choices"][0]["message"]["content"] == "ok"
    # Groq's edge rejects Python-urllib's default agent with HTTP 403/1010.
    assert captured["headers"]["user-agent"] == "AIPDFAssistant/1.0"
    assert captured["headers"]["accept"] == "application/json"


def test_groq_gpt_oss_payload_limits_reasoning():
    seen = {}

    def transport(url, payload, headers, timeout):
        seen.update(payload)
        return {"choices": [{"message": {"content": "answer"}}]}

    provider = Provider("Groq", "test-key", "openai/gpt-oss-20b", llm.GROQ_BASE_URL)
    assert chat_completion(provider, [{"role": "user", "content": "hi"}], transport) == "answer"
    assert seen["reasoning_effort"] == "low"
    assert seen["max_completion_tokens"] == 2000


def test_openai_payload_unchanged():
    seen = {}

    def transport(url, payload, headers, timeout):
        seen.update(payload)
        return {"choices": [{"message": {"content": "answer"}}]}

    provider = Provider("OpenAI", "test-key", "gpt-4o-mini", llm.OPENAI_BASE_URL)
    chat_completion(provider, [{"role": "user", "content": "hi"}], transport)
    assert "reasoning_effort" not in seen
    assert "max_completion_tokens" not in seen
