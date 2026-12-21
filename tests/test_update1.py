"""Tests for Update 1. Sample PDFs are generated here (no binary fixtures,
no real API keys, LLM HTTP is mocked)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pdf_assistant.core import (  # noqa: E402
    Chunk,
    TfidfIndex,
    chat_to_markdown,
    chunk_pages,
    extract_pages,
    extractive_answer,
    extractive_summary,
    process_uploads,
)
from pdf_assistant.llm import (  # noqa: E402
    answer_question,
    select_provider,
    summarize,
)


def make_pdf(pages: list[list[str]]) -> bytes:
    """Build a tiny valid multi-page PDF with extractable text."""
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)  # 1-based object number

    font_id = 3 + 2 * len(pages)
    page_ids = [3 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for i, lines in enumerate(pages):
        content_id = page_ids[i] + 1
        add(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        stream_lines = ["BT /F1 12 Tf 72 720 Td"]
        for j, line in enumerate(lines):
            escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if j:
                stream_lines.append("0 -18 Td")
            stream_lines.append(f"({escaped}) Tj")
        stream_lines.append("ET")
        stream = "\n".join(stream_lines).encode()
        add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
    add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)


WATER = make_pdf([
    ["The water cycle moves water through evaporation and condensation.",
     "Evaporation happens when the sun heats water in rivers and oceans."],
    ["Condensation forms clouds when water vapour cools high in the sky.",
     "Precipitation returns water to the ground as rain or snow."],
])
PHOTOSYNTHESIS = make_pdf([
    ["Photosynthesis is how green plants make food using sunlight.",
     "Leaves take in carbon dioxide and roots absorb water from soil."],
])


def test_extraction_keeps_page_metadata():
    pages, result = extract_pages("water.pdf", WATER)
    assert result.error is None
    assert result.pages == 2
    assert result.chars > 100
    assert [p.page for p in pages] == [1, 2]
    assert all(p.source == "water.pdf" for p in pages)


def test_chunking_preserves_source_and_page():
    pages, _ = extract_pages("water.pdf", WATER)
    chunks = chunk_pages(pages, size=120, overlap=20)
    assert chunks
    assert all(c.source == "water.pdf" for c in chunks)
    assert {c.page for c in chunks} == {1, 2}
    assert chunks[0].citation == "[water.pdf, p. 1]"


def test_multiple_pdfs_and_retrieval_ranking():
    processed = process_uploads(
        [("water.pdf", WATER), ("plants.pdf", PHOTOSYNTHESIS)]
    )
    assert len(processed.usable_files) == 2
    index = TfidfIndex(processed.chunks)
    hits = index.search("How does evaporation happen in the water cycle?")
    assert hits
    assert hits[0].chunk.source == "water.pdf"
    assert hits[0].chunk.page == 1
    hits = index.search("How do plants make food with sunlight?")
    assert hits[0].chunk.source == "plants.pdf"


def test_duplicate_scanned_and_corrupt_handling():
    blank = make_pdf([[]])  # image-only style page: no text
    processed = process_uploads([
        ("water.pdf", WATER),
        ("water-copy.pdf", WATER),
        ("scan.pdf", blank),
        ("broken.pdf", b"this is not a pdf at all"),
    ])
    by_name = {f.name: f for f in processed.files}
    assert by_name["water-copy.pdf"].duplicate_of == "water.pdf"
    assert any("scanned" in w for w in by_name["scan.pdf"].warnings)
    assert by_name["broken.pdf"].error
    # The good file still works despite the bad ones.
    assert processed.chunks
    assert processed.usable_files[0].name == "water.pdf"


def test_limits_are_clear_not_silent():
    processed = process_uploads(
        [("a.pdf", WATER), ("b.pdf", PHOTOSYNTHESIS)], max_files=1
    )
    assert any("Only the first 1" in m for m in processed.messages)
    processed = process_uploads([("big.pdf", WATER)], max_file_bytes=10)
    assert "larger than" in processed.files[0].error


def test_extractive_answer_has_citations_and_not_found():
    processed = process_uploads([("water.pdf", WATER)])
    index = TfidfIndex(processed.chunks)
    hits = index.search("What forms clouds during condensation?")
    answer = extractive_answer("What forms clouds during condensation?", hits)
    assert "[water.pdf, p. 2]" in answer
    assert extractive_answer("Who won the football match?", []) .startswith(
        "I could not find this"
    )


def test_extractive_summary_has_citations():
    processed = process_uploads([("water.pdf", WATER), ("plants.pdf", PHOTOSYNTHESIS)])
    summary = extractive_summary(processed.chunks)
    assert "p. " in summary
    assert summary.count("- ") >= 2


def test_chat_export_includes_sources():
    md = chat_to_markdown(
        [
            {"role": "user", "content": "What is evaporation?"},
            {"role": "assistant", "content": "Sun heats water. [water.pdf, p. 1]",
             "sources": [{"file": "water.pdf", "page": 1, "text": "..."}]},
        ],
        ["water.pdf"],
    )
    assert "water.pdf, page 1" in md
    assert "## You" in md and "## Assistant" in md


def test_provider_selection_groq_first_and_defaults():
    assert select_provider({}) is None
    provider = select_provider({"OPENAI_API_KEY": "test-openai"})
    assert provider.name == "OpenAI"
    provider = select_provider(
        {"GROQ_API_KEY": "test-groq", "OPENAI_API_KEY": "test-openai"}
    )
    assert provider.name == "Groq"
    assert provider.model == "openai/gpt-oss-20b"
    provider = select_provider(
        {"GROQ_API_KEY": "test-groq", "GROQ_MODEL": "custom-model"}
    )
    assert provider.model == "custom-model"


def _mock_transport(captured):
    def transport(url, payload, headers, timeout):
        captured.update(url=url, payload=payload, headers=headers)
        return {"choices": [{"message": {"content":
                "Evaporation is driven by the sun. [water.pdf, p. 1]"}}]}
    return transport


def test_llm_answer_with_mocked_http():
    processed = process_uploads([("water.pdf", WATER)])
    hits = TfidfIndex(processed.chunks).search("How does evaporation happen?")
    captured = {}
    result = answer_question(
        "How does evaporation happen?", hits,
        {"GROQ_API_KEY": "test-groq"}, transport=_mock_transport(captured),
    )
    assert result.mode.startswith("Groq")
    assert "[water.pdf, p. 1]" in result.text
    assert captured["url"].endswith("/chat/completions")
    assert captured["payload"]["model"] == "openai/gpt-oss-20b"
    assert result.sources and result.sources[0]["page"] == 1


def test_no_key_and_provider_failure_fall_back_without_crash():
    processed = process_uploads([("water.pdf", WATER)])
    hits = TfidfIndex(processed.chunks).search("How does evaporation happen?")
    result = answer_question("How does evaporation happen?", hits, {})
    assert result.mode == "No-key extractive mode"
    assert "[water.pdf, p. 1]" in result.text
    assert result.notice

    def failing(url, payload, headers, timeout):
        raise RuntimeError("boom")

    result = answer_question(
        "How does evaporation happen?", hits,
        {"GROQ_API_KEY": "test-groq"}, transport=failing,
    )
    assert "fallback" in result.mode
    assert "[water.pdf, p. 1]" in result.text


def test_summary_no_key_and_cap_notice():
    processed = process_uploads([("water.pdf", WATER)])
    result = summarize(processed.chunks, {})
    assert result.mode == "No-key extractive mode"
    assert "p. " in result.text

    many = [
        Chunk(source="long.pdf", page=i + 1,
              text=f"Section {i} explains topic number {i} in clear detail "
                   f"for students learning the subject step by step.",
              index=i)
        for i in range(60)
    ]
    captured = {}
    result = summarize(
        many, {"GROQ_API_KEY": "test-groq"}, transport=_mock_transport(captured)
    )
    assert result.notice and "long document" in result.notice
    assert result.sources
