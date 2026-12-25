"""Optional LLM layer: Groq first (free), OpenAI optional, extractive fallback.

Keys are read only from environment variables / Streamlit secrets by the
caller and passed in as an ``env`` mapping. Keys are never logged, never
written to files, and never shown in the UI. With no key at all the app
still works: answers and summaries come from the document's own passages
with citations, clearly labelled as no-key mode.

Both providers use the OpenAI-compatible chat-completions shape, called
with the standard library only (no extra SDK to install).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Mapping

from .core import (
    NOT_FOUND,
    Chunk,
    Retrieved,
    extractive_answer,
    extractive_summary,
    small_talk_reply,
)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
OPENAI_BASE_URL = "https://api.openai.com/v1"

# Summary caps are explicit, never silent: at most this many chunks are sent
# to the LLM; longer documents are sampled evenly and the user is told.
MAX_SUMMARY_CHUNKS = 40
SUMMARY_GROUP_SIZE = 8

Transport = Callable[[str, dict, dict, float], dict]


class LLMError(Exception):
    """Provider failure with a user-safe message (never contains the key)."""


@dataclass
class Provider:
    name: str  # "Groq" or "OpenAI"
    api_key: str
    model: str
    base_url: str


@dataclass
class AnswerResult:
    text: str
    mode: str  # e.g. "Groq (openai/gpt-oss-20b)" or "No-key extractive mode"
    sources: list[dict]
    notice: str | None = None


def select_provider(env: Mapping[str, str]) -> Provider | None:
    groq_key = (env.get("GROQ_API_KEY") or "").strip()
    if groq_key:
        return Provider(
            name="Groq",
            api_key=groq_key,
            model=(env.get("GROQ_MODEL") or DEFAULT_GROQ_MODEL).strip(),
            base_url=(env.get("GROQ_BASE_URL") or GROQ_BASE_URL).rstrip("/"),
        )
    openai_key = (env.get("OPENAI_API_KEY") or "").strip()
    if openai_key:
        return Provider(
            name="OpenAI",
            api_key=openai_key,
            model=(env.get("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL).strip(),
            base_url=(env.get("OPENAI_BASE_URL") or OPENAI_BASE_URL).rstrip("/"),
        )
    return None


def mode_label(env: Mapping[str, str]) -> tuple[str, str]:
    """Short UI label for the active mode. Never reveals any key value."""
    provider = select_provider(env)
    if provider is None:
        return (
            "Free no-key mode",
            "Answers come directly from your document passages, with page "
            "citations. Add a free Groq key in the host secrets later for "
            "fuller AI answers — no card needed.",
        )
    return (
        f"{provider.name} AI mode",
        f"Fuller AI answers using {provider.model}, grounded in your PDFs "
        "with page citations. If the provider is unavailable, the app "
        "falls back to document passages automatically.",
    )


def _urllib_transport(url: str, payload: dict, headers: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        # Explicit User-Agent: Groq's edge (Cloudflare) rejects the default
        # Python-urllib agent with HTTP 403 (error 1010), seen live 2026-12-25
        # and earlier on Restaurant AI. Identify the app instead.
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AIPDFAssistant/1.0",
            **headers,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise LLMError(f"Provider returned HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        raise LLMError("Could not reach the AI provider.") from None


def chat_completion(
    provider: Provider,
    messages: list[dict],
    transport: Transport | None = None,
    timeout: float = 45.0,
) -> str:
    send = transport or _urllib_transport
    payload = {"model": provider.model, "messages": messages, "temperature": 0.2}
    if provider.name == "Groq" and "gpt-oss" in provider.model:
        # Reasoning models can spend the whole completion budget thinking and
        # return empty visible text; keep reasoning low with room to answer.
        payload["reasoning_effort"] = "low"
        payload["max_completion_tokens"] = 2000
    headers = {"Authorization": f"Bearer {provider.api_key}"}
    data = send(f"{provider.base_url}/chat/completions", payload, headers, timeout)
    try:
        content = data["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError):
        raise LLMError("Provider returned an unexpected response.") from None
    if not content:
        raise LLMError("Provider returned an empty answer.")
    return content


def _context_block(retrieved: list[Retrieved]) -> str:
    return "\n\n".join(
        f"{item.chunk.citation}\n{item.chunk.text}" for item in retrieved
    )


def answer_question(
    question: str,
    retrieved: list[Retrieved],
    env: Mapping[str, str],
    transport: Transport | None = None,
) -> AnswerResult:
    reply = small_talk_reply(question)
    if reply is not None:
        return AnswerResult(text=reply, mode="Assistant", sources=[])
    sources = [item.chunk.source_dict(item.score) for item in retrieved]
    if not retrieved:
        return AnswerResult(text=NOT_FOUND, mode="Document search", sources=[])
    provider = select_provider(env)
    if provider is None:
        return AnswerResult(
            text=extractive_answer(question, retrieved),
            mode="No-key extractive mode",
            sources=sources,
            notice=(
                "No API key is configured, so this answer is taken directly "
                "from the document passages below. Add a free Groq key in "
                "the host secrets for fuller AI answers."
            ),
        )
    messages = [
        {
            "role": "system",
            "content": (
                "You answer questions about uploaded PDFs using ONLY the "
                "context provided. Cite every factual claim like "
                "[file.pdf, p. 3] using the citations shown in the context. "
                "If the context does not contain the answer, say you could "
                "not find it in the uploaded PDF(s). Never invent facts, "
                "page numbers, or sources."
            ),
        },
        {
            "role": "user",
            "content": f"Context:\n{_context_block(retrieved)}\n\nQuestion: {question}",
        },
    ]
    try:
        text = chat_completion(provider, messages, transport=transport)
        return AnswerResult(
            text=text, mode=f"{provider.name} ({provider.model})", sources=sources
        )
    except Exception as exc:  # provider down / bad key / timeout -> still answer
        reason = str(exc) if isinstance(exc, LLMError) else "AI provider error."
        return AnswerResult(
            text=extractive_answer(question, retrieved),
            mode="No-key extractive mode (fallback)",
            sources=sources,
            notice=f"{provider.name} could not be used ({reason}) "
                   "Showing passages from the document instead.",
        )


def _sample_evenly(chunks: list[Chunk], cap: int) -> tuple[list[Chunk], bool]:
    if len(chunks) <= cap:
        return chunks, False
    step = len(chunks) / cap
    sampled = [chunks[int(i * step)] for i in range(cap)]
    return sampled, True


def summarize(
    chunks: list[Chunk],
    env: Mapping[str, str],
    transport: Transport | None = None,
) -> AnswerResult:
    if not chunks:
        return AnswerResult(
            text="Upload a readable PDF first, then summarize.",
            mode="Document search", sources=[],
        )
    sampled, capped = _sample_evenly(chunks, MAX_SUMMARY_CHUNKS)
    cap_notice = (
        f"This is a long document ({len(chunks)} sections). The summary "
        f"uses {len(sampled)} evenly spaced sections so it stays fast and "
        "free; ask questions in chat for any specific part."
        if capped else None
    )
    sources: list[dict] = []
    seen = set()
    for chunk in sampled:
        key = (chunk.source, chunk.page)
        if key not in seen:
            seen.add(key)
            sources.append(chunk.source_dict())

    provider = select_provider(env)
    if provider is None:
        return AnswerResult(
            text=extractive_summary(chunks),
            mode="No-key extractive mode",
            sources=sources,
            notice=cap_notice or (
                "No API key is configured, so these key points are picked "
                "directly from the document. Add a free Groq key in the "
                "host secrets for a fuller AI summary."
            ),
        )

    def ask(context: str, instruction: str) -> str:
        return chat_completion(
            provider,
            [
                {"role": "system", "content": (
                    "You summarize PDF content using ONLY the context. "
                    "Keep citations like [file.pdf, p. 3] on every point. "
                    "Use simple, clear language.")},
                {"role": "user", "content": f"{instruction}\n\nContext:\n{context}"},
            ],
            transport=transport,
        )

    try:
        groups = [
            sampled[i:i + SUMMARY_GROUP_SIZE]
            for i in range(0, len(sampled), SUMMARY_GROUP_SIZE)
        ]
        if len(groups) == 1:
            text = ask(
                "\n\n".join(f"{c.citation}\n{c.text}" for c in sampled),
                "Write a short summary paragraph, then 5-8 key-point bullets.",
            )
        else:
            partials = [
                ask(
                    "\n\n".join(f"{c.citation}\n{c.text}" for c in group),
                    "Summarize this part in 3-5 bullets with citations.",
                )
                for group in groups
            ]
            text = ask(
                "\n\n".join(partials),
                "Combine these part-summaries into one short summary "
                "paragraph plus 5-8 key-point bullets, keeping citations.",
            )
        return AnswerResult(
            text=text, mode=f"{provider.name} ({provider.model})",
            sources=sources, notice=cap_notice,
        )
    except Exception as exc:
        reason = str(exc) if isinstance(exc, LLMError) else "AI provider error."
        return AnswerResult(
            text=extractive_summary(chunks),
            mode="No-key extractive mode (fallback)",
            sources=sources,
            notice=f"{provider.name} could not be used ({reason}) "
                   "Showing key points from the document instead.",
        )
