"""Built-in sample PDFs for the one-click demo (Update 2).

The sample documents are generated in code as small, valid PDFs with
extractable text — no binary files in the repo and no extra dependency.
They go through exactly the same extraction / chunking / citation pipeline
as a user's own uploads, so a visitor (or a company reviewing the project)
can try questions, summaries, and page citations instantly without a file.
"""

from __future__ import annotations

import textwrap

# (filename, [page, ...]) where each page is a list of paragraphs.
_SAMPLE_PAGES: list[tuple[str, list[list[str]]]] = [
    (
        "sample-water-cycle.pdf",
        [
            [
                "The Water Cycle",
                "The water cycle is the continuous journey of water between the "
                "Earth and the sky. It has no beginning and no end, and the same "
                "water is recycled again and again through evaporation, "
                "condensation, precipitation, and collection.",
                "Evaporation happens when the sun heats water in rivers, lakes, "
                "and oceans. The warm water turns into an invisible gas called "
                "water vapour and rises into the air. Plants also release water "
                "vapour from their leaves in a process called transpiration.",
            ],
            [
                "Condensation and Clouds",
                "As water vapour rises, it cools down high in the sky. The cool "
                "vapour changes back into tiny liquid droplets, and millions of "
                "these droplets together form clouds. This change from gas to "
                "liquid is called condensation.",
                "Precipitation happens when the droplets in a cloud become too "
                "heavy to float. The water then falls back to the ground as "
                "rain, snow, sleet, or hail, depending on the temperature of "
                "the air it falls through.",
            ],
            [
                "Collection and Groundwater",
                "After precipitation, water collects in rivers, lakes, and "
                "oceans, and some of it soaks into the soil. Water stored "
                "underground in rocks and soil is called groundwater, and "
                "people reach it through wells and tube wells.",
                "The water cycle cleans and moves fresh water around the "
                "planet, which is why protecting rivers and reducing pollution "
                "keeps drinking water safe for people, animals, and farms.",
            ],
        ],
    ),
    (
        "sample-photosynthesis.pdf",
        [
            [
                "Photosynthesis: How Plants Make Food",
                "Photosynthesis is how green plants make their own food using "
                "sunlight, water, and carbon dioxide. The green pigment in "
                "leaves, called chlorophyll, captures sunlight and starts the "
                "process inside tiny structures named chloroplasts.",
                "Roots absorb water and minerals from the soil, and the stem "
                "carries the water up to the leaves. Small openings under the "
                "leaves, called stomata, take in carbon dioxide from the air.",
            ],
            [
                "Why Photosynthesis Matters",
                "During photosynthesis the plant produces glucose, a sugar that "
                "stores energy for growth. Oxygen is released as a by-product, "
                "and almost all the oxygen in our atmosphere comes from "
                "photosynthesis by plants and ocean algae.",
                "Farmers depend on photosynthesis for every crop they grow, so "
                "sunlight, water, and healthy soil decide how much food a field "
                "can produce in a season.",
            ],
        ],
    ),
]

SAMPLE_NAMES = [name for name, _ in _SAMPLE_PAGES]

# Starter questions that work well on the sample documents. They share words
# with the text, so even the free no-key search answers them with citations.
SAMPLE_STARTER_QUESTIONS = [
    "How does evaporation happen in the water cycle?",
    "What forms clouds during condensation?",
    "How do plants make food using sunlight?",
    "Why is photosynthesis important for oxygen?",
]

GENERIC_STARTER_QUESTIONS = [
    "What are the main topics in this document?",
    "What are the most important points to remember?",
    "Explain the key terms used in this document.",
]


def starter_questions(using_sample: bool) -> list[str]:
    """Suggested first questions; sample questions match the sample text."""
    return list(SAMPLE_STARTER_QUESTIONS if using_sample else GENERIC_STARTER_QUESTIONS)


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf_bytes(pages: list[list[str]], wrap: int = 88) -> bytes:
    """Build a small valid multi-page PDF with extractable text.

    Each page is a list of paragraphs; the first paragraph of a page is
    rendered as a larger heading. Pure standard library.
    """
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)  # 1-based object number

    font_id = 3 + 2 * len(pages)
    page_ids = [3 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for i, paragraphs in enumerate(pages):
        content_id = page_ids[i] + 1
        add(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()
        )
        lines = ["BT /F1 16 Tf 56 736 Td"]
        y = 736
        for p_index, paragraph in enumerate(paragraphs):
            if p_index == 0:
                lines.append(f"({_escape(paragraph)}) Tj")
                lines.append("/F1 11.5 Tf")
                y -= 30
                lines.append("0 -30 Td")
            else:
                for wrapped in textwrap.wrap(paragraph, width=wrap):
                    lines.append(f"({_escape(wrapped)}) Tj")
                    lines.append("0 -16 Td")
                    y -= 16
                lines.append("0 -10 Td")
                y -= 10
        lines.append("ET")
        stream = "\n".join(lines).encode("latin-1", "replace")
        add(
            b"<< /Length " + str(len(stream)).encode()
            + b" >>\nstream\n" + stream + b"\nendstream"
        )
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


def sample_documents() -> list[tuple[str, bytes]]:
    """The built-in sample PDFs as (filename, bytes) upload pairs."""
    return [(name, make_pdf_bytes(pages)) for name, pages in _SAMPLE_PAGES]
