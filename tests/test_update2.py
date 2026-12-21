"""Tests for Update 2: sample PDFs, starter questions, mode label,
deployment config. No real API keys; everything runs offline."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pdf_assistant.core import TfidfIndex, process_uploads  # noqa: E402
from pdf_assistant.llm import answer_question, mode_label, summarize  # noqa: E402
from pdf_assistant.sample import (  # noqa: E402
    SAMPLE_NAMES,
    make_pdf_bytes,
    sample_documents,
    starter_questions,
)

ROOT = Path(__file__).resolve().parents[1]


def test_sample_documents_are_real_multipage_pdfs():
    docs = sample_documents()
    assert [name for name, _ in docs] == SAMPLE_NAMES
    for name, data in docs:
        assert data.startswith(b"%PDF-")
        assert len(data) < 50_000  # generated in code, stays tiny
    processed = process_uploads(docs)
    assert len(processed.usable_files) == 2
    pages = {f.name: f.pages for f in processed.files}
    assert pages["sample-water-cycle.pdf"] == 3
    assert pages["sample-photosynthesis.pdf"] == 2
    assert processed.chunks
    assert all(c.source in SAMPLE_NAMES for c in processed.chunks)


def test_sample_questions_answer_with_citations_no_key():
    processed = process_uploads(sample_documents())
    index = TfidfIndex(processed.chunks)
    for question in starter_questions(using_sample=True):
        hits = index.search(question, k=5)
        result = answer_question(question, hits, {})
        assert result.mode == "No-key extractive mode"
        assert "sample-" in result.text and ", p. " in result.text
        assert result.sources
    summary = summarize(processed.chunks, {})
    assert "sample-" in summary.text and ", p. " in summary.text


def test_sample_plus_upload_and_duplicate_sample():
    docs = sample_documents()
    # Same sample loaded twice (e.g. user also uploads it) is deduped.
    processed = process_uploads(docs + docs[:1])
    duplicates = [f for f in processed.files if f.duplicate_of]
    assert len(duplicates) == 1
    assert len(processed.usable_files) == 2


def test_make_pdf_bytes_wraps_long_paragraphs():
    data = make_pdf_bytes([["Heading", "word " * 60 + "ending sentence here."]])
    processed = process_uploads([("wrapped.pdf", data)])
    assert processed.chunks
    assert "ending sentence" in processed.chunks[0].text


def test_starter_questions_sample_vs_generic():
    sample_qs = starter_questions(using_sample=True)
    generic_qs = starter_questions(using_sample=False)
    assert any("evaporation" in q for q in sample_qs)
    assert generic_qs and generic_qs != sample_qs
    assert len(sample_qs) == 4


def test_mode_label_never_reveals_key():
    title, detail = mode_label({})
    assert title == "Free no-key mode"
    title, detail = mode_label({"GROQ_API_KEY": "test-secret-value"})
    assert title == "Groq AI mode"
    assert "test-secret-value" not in title + detail
    title, detail = mode_label({"OPENAI_API_KEY": "test-secret-value"})
    assert title == "OpenAI AI mode"
    assert "test-secret-value" not in title + detail


def test_deployment_files_present_and_safe():
    config = (ROOT / ".streamlit" / "config.toml").read_text()
    assert 'base = "light"' in config
    assert "textColor" in config
    assert "API_KEY" not in config  # theme config holds no secrets
    gitignore = (ROOT / ".gitignore").read_text()
    assert ".streamlit/secrets.toml" in gitignore
    assert ".env" in gitignore
    requirements = (ROOT / "requirements.txt").read_text().lower()
    assert "streamlit" in requirements and "pdfplumber" in requirements
    # Dependencies stay minimal for a fast free-tier install.
    assert "langchain" not in requirements and "faiss" not in requirements
    readme = (ROOT / "README.md").read_text()
    assert "Try sample PDFs" in readme
    assert "streamlit run app.py" in readme
    deployment = (ROOT / "DEPLOYMENT.md").read_text()
    assert "dhruvmathur78-dev/ai-pdf-assistant" in deployment
    assert "GROQ_API_KEY" in deployment
