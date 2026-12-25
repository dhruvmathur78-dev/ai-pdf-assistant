"""Core document processing for AI PDF Assistant.

Design notes
------------
* Page-aware: every chunk keeps its source filename and 1-based page number,
  so every answer/summary point can cite ``[file.pdf, p. 3]``.
* Free local retrieval: a small pure-Python TF-IDF index with cosine
  similarity. No paid embeddings, no large model download, and nothing to
  install beyond pdfplumber. TF-IDF matches shared words, so it is weaker
  than semantic embeddings for paraphrased questions; the index sits behind
  a tiny interface (``build``/``search``) so embeddings can replace it later.
* No network and no API keys in this module.
"""

from __future__ import annotations

import hashlib
import io
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import pdfplumber

# Sensible demo limits. They are shown in the UI and in the report; nothing
# is silently truncated.
MAX_FILES = 10
MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB per file
MAX_TOTAL_PAGES = 300
CHUNK_SIZE = 900
CHUNK_OVERLAP = 150

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "how", "in", "is", "it", "its", "of", "on", "or", "that", "the",
    "this", "to", "was", "were", "what", "when", "where", "which", "who",
    "why", "will", "with", "does", "do", "can", "about", "into", "than",
    "then", "there", "their", "they", "them", "you", "your", "please",
    "tell", "explain", "describe", "give", "me",
    # Hinglish question words, so mixed-language questions still match
    # the document's content words.
    "kya", "hai", "hain", "hota", "hoti", "hote", "ka", "ki", "ke",
    "mein", "samjhao", "batao", "kaise", "kyun", "aur", "bhi", "yeh",
    "woh", "nahi", "karo", "chahiye", "matlab", "wala", "wali",
}

# Unicode-aware tokens: Latin/digits plus combining marks and the
# Devanagari block (excluding the danda ।), so Hindi words like पानी
# stay one token instead of vanishing from the index.
_TOKEN_RE = re.compile(
    r"(?:[^\W_]|[\u0300-\u036f\u0900-\u0963\u0966-\u097f\u200c\u200d])+")
_SENTENCE_RE = re.compile(r"(?<=[.!?।])\s+")


def markdown_escape(text: str) -> str:
    """Escape text so PDF/filename content cannot inject Markdown links."""
    return re.sub(r"([\\`*_\[\]()#<>])", r"\\\1", str(text))


@dataclass
class PageText:
    source: str
    page: int  # 1-based
    text: str


@dataclass
class Chunk:
    source: str
    page: int  # 1-based
    text: str
    index: int = 0

    @property
    def citation(self) -> str:
        source = self.source.replace("[", "(").replace("]", ")")
        return f"[{source}, p. {self.page}]"

    def source_dict(self, score: float | None = None) -> dict:
        data = {"file": self.source, "page": self.page, "text": self.text}
        if score is not None:
            data["score"] = round(score, 4)
        return data


@dataclass
class FileResult:
    name: str
    content_hash: str
    pages: int = 0
    chars: int = 0
    chunks: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    duplicate_of: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.duplicate_of is None and self.chunks > 0


@dataclass
class ProcessedUploads:
    files: list[FileResult]
    chunks: list[Chunk]
    messages: list[str] = field(default_factory=list)

    @property
    def usable_files(self) -> list[FileResult]:
        return [f for f in self.files if f.ok]


@dataclass
class Retrieved:
    chunk: Chunk
    score: float


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_pages(
    name: str, data: bytes, max_pages: int | None = None,
    total_page_limit: int | None = None,
) -> tuple[list[PageText], FileResult]:
    """Extract page-aware text from one PDF. Never raises for bad input.

    The page count is checked *before* extracting any text, so a PDF
    with thousands of pages is rejected without doing the work.
    """
    result = FileResult(name=name, content_hash=content_hash(data))
    if not data:
        result.error = "The file is empty."
        return [], result
    try:
        pages: list[PageText] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            result.pages = len(pdf.pages)
            if max_pages is not None and result.pages > max_pages:
                limit = total_page_limit or max_pages
                result.error = (
                    f"Skipped: this PDF has {result.pages} pages and "
                    f"together the PDFs would exceed the {limit}-page limit."
                )
                return [], result
            for number, page in enumerate(pdf.pages, start=1):
                # extract_text() returns None for image-only pages.
                text = page.extract_text() or ""
                text = text.strip()
                result.chars += len(text)
                if text:
                    pages.append(PageText(source=name, page=number, text=text))
    except Exception:  # corrupt / not really a PDF / encrypted, etc.
        result.error = (
            "Could not read this PDF. It may be corrupt, password-protected, "
            "or not a real PDF file."
        )
        return [], result

    if result.pages == 0:
        result.error = "This PDF has no pages."
    elif result.chars == 0:
        result.warnings.append(
            "No readable text found. This looks like a scanned/image PDF; "
            "OCR support is planned for a later update."
        )
    return pages, result


def _split_long(text: str, size: int, overlap: int) -> list[str]:
    pieces, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        pieces.append(text[start:end].strip())
        if end == len(text):
            break
        start = max(end - overlap, start + 1)
    return [p for p in pieces if p]


def chunk_pages(
    pages: list[PageText], size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP
) -> list[Chunk]:
    """Chunk within each page so citations stay exact (never cross pages)."""
    chunks: list[Chunk] = []
    for page in pages:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", page.text) if p.strip()]
        if not paragraphs:
            paragraphs = [page.text]
        current = ""
        for para in paragraphs:
            para = re.sub(r"\s+", " ", para)
            if len(para) > size:
                if current:
                    chunks.append(Chunk(page.source, page.page, current))
                    current = ""
                for piece in _split_long(para, size, overlap):
                    chunks.append(Chunk(page.source, page.page, piece))
            elif not current:
                current = para
            elif len(current) + 1 + len(para) <= size:
                current = f"{current} {para}"
            else:
                chunks.append(Chunk(page.source, page.page, current))
                tail = current[-overlap:] if overlap else ""
                current = f"{tail} {para}".strip() if tail else para
        if current:
            chunks.append(Chunk(page.source, page.page, current))
    for i, chunk in enumerate(chunks):
        chunk.index = i
    return chunks


def process_uploads(
    uploads: list[tuple[str, bytes]],
    max_files: int = MAX_FILES,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_total_pages: int = MAX_TOTAL_PAGES,
) -> ProcessedUploads:
    """Process uploaded (name, bytes) pairs with dedupe and clear limits."""
    files: list[FileResult] = []
    all_pages: list[PageText] = []
    messages: list[str] = []
    seen: dict[str, str] = {}
    used_names: set[str] = set()
    total_pages = 0

    if len(uploads) > max_files:
        messages.append(
            f"Only the first {max_files} files were processed "
            f"(limit: {max_files} PDFs at a time)."
        )
        uploads = uploads[:max_files]

    for name, data in uploads:
        digest = content_hash(data)
        if digest in seen:
            used_names.add(name)
            files.append(
                FileResult(name=name, content_hash=digest, duplicate_of=seen[digest],
                           warnings=[f"Duplicate of {seen[digest]} — skipped."])
            )
            continue
        # Two different PDFs can share a filename (notes.pdf twice).
        # Give later ones a distinct display name so citations and
        # per-file stats never merge two documents into one.
        if name in used_names:
            stem, dot, ext = name.rpartition(".")
            suffix = 2
            candidate = f"{stem} ({suffix}){dot}{ext}" if dot else \
                f"{name} ({suffix})"
            while candidate in used_names:
                suffix += 1
                candidate = f"{stem} ({suffix}){dot}{ext}" if dot else \
                    f"{name} ({suffix})"
            name = candidate
        used_names.add(name)
        seen[digest] = name
        if len(data) > max_file_bytes:
            files.append(
                FileResult(
                    name=name, content_hash=digest,
                    error=f"File is larger than the {max_file_bytes // (1024 * 1024)} MB limit.",
                )
            )
            continue
        pages, result = extract_pages(
            name, data, max_pages=max_total_pages - total_pages,
            total_page_limit=max_total_pages)
        if result.error is None:
            total_pages += result.pages
        page_chunks = chunk_pages(pages)
        result.chunks = len(page_chunks)
        files.append(result)
        all_pages.extend(pages)

    chunks = chunk_pages(all_pages)
    # Keep per-file chunk counts consistent with the final chunk list.
    counts = Counter(c.source for c in chunks)
    for f in files:
        if f.ok or (f.error is None and f.duplicate_of is None):
            f.chunks = counts.get(f.name, 0)
    return ProcessedUploads(files=files, chunks=chunks, messages=messages)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


class TfidfIndex:
    """Small TF-IDF + cosine index. Interface allows embeddings later."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self._vectors: list[dict[str, float]] = []
        doc_freq: Counter[str] = Counter()
        tokenized = []
        for chunk in chunks:
            tokens = tokenize(chunk.text)
            tokenized.append(tokens)
            doc_freq.update(set(tokens))
        n = max(len(chunks), 1)
        self._idf = {
            term: math.log((1 + n) / (1 + df)) + 1.0 for term, df in doc_freq.items()
        }
        for tokens in tokenized:
            self._vectors.append(self._vectorize(tokens))

    def _vectorize(self, tokens: list[str]) -> dict[str, float]:
        if not tokens:
            return {}
        counts = Counter(tokens)
        vec = {
            term: (1 + math.log(count)) * self._idf.get(term, 1.0)
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {term: v / norm for term, v in vec.items()}

    def search(self, query: str, k: int = 5, min_score: float = 0.03) -> list[Retrieved]:
        if not self.chunks:
            return []
        query_vec = self._vectorize(tokenize(query))
        if not query_vec:
            return []
        phrase = query.strip().lower()
        scored: list[Retrieved] = []
        for chunk, vec in zip(self.chunks, self._vectors):
            score = sum(weight * vec.get(term, 0.0) for term, weight in query_vec.items())
            if len(phrase) > 12 and phrase in chunk.text.lower():
                score += 0.15  # exact-phrase bonus
            if score >= min_score:
                scored.append(Retrieved(chunk=chunk, score=score))
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:k]


def split_sentences(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    return [s.strip() for s in _SENTENCE_RE.split(text) if len(s.strip()) > 25]


NOT_FOUND = (
    "I could not find this in the uploaded PDF(s). "
    "Try asking with words that appear in the document, or upload the PDF "
    "that contains this information."
)

_GREETINGS = {
    "hi", "hii", "hiii", "hello", "hey", "namaste", "namaskar",
    "good morning", "good afternoon", "good evening", "salam",
    "sat sri akal",
}
_THANKS = {"thanks", "thank you", "thankyou", "dhanyavaad", "dhanyawad",
           "shukriya", "great", "nice", "good", "ok", "okay"}


def small_talk_reply(question: str) -> str | None:
    """Friendly reply for greetings/thanks/empty input, else None.

    Real users say "hii" or "namaste" first; answering "not found in
    the PDF" to that feels broken.
    """
    if not any(char.isalnum() for char in (question or "")):
        cleaned = ""
    else:
        cleaned = re.sub(r"[^a-z ]", "", (question or "").lower())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:  # e.g. a Hindi question — not small talk
            return None
    if not cleaned:
        return ("Please type a question about your PDF — for example, "
                "\"What is this document about?\" — or press a starter "
                "question above.")
    if cleaned in _GREETINGS:
        return ("Hello! 👋 Ask me anything about your PDF(s) and I will "
                "answer with the exact source file and page number. You "
                "can also press Summarize PDFs, or generate a cartoon "
                "explainer below.")
    if cleaned in _THANKS:
        return ("You're welcome! Ask another question, summarize the "
                "PDF, or turn it into a cartoon explainer below.")
    return None


def extractive_answer(question: str, retrieved: list[Retrieved], max_points: int = 4) -> str:
    """Answer from the retrieved passages themselves (no-key mode)."""
    if not retrieved:
        return NOT_FOUND
    query_terms = set(tokenize(question))
    candidates: list[tuple[float, str, Chunk]] = []
    for item in retrieved:
        for sentence in split_sentences(item.chunk.text):
            overlap = len(query_terms & set(tokenize(sentence)))
            if overlap == 0 and query_terms:
                continue
            candidates.append((item.score + 0.1 * overlap, sentence, item.chunk))
    if not candidates:
        # Fall back to the best passage, trimmed, with its citation.
        best = retrieved[0].chunk
        snippet = best.text[:500].strip()
        return f"From the document: {markdown_escape(snippet)} {best.citation}"
    candidates.sort(key=lambda c: c[0], reverse=True)
    lines, used = [], set()
    for _, sentence, chunk in candidates:
        key = sentence.lower()[:80]
        if key in used:
            continue
        used.add(key)
        lines.append(f"- {markdown_escape(sentence)} {chunk.citation}")
        if len(lines) >= max_points:
            break
    return "\n".join(lines)


def extractive_summary(chunks: list[Chunk], max_points: int = 8) -> str:
    """Key-point summary picked from the document's own sentences."""
    if not chunks:
        return "There is no readable text to summarize yet."
    freq: Counter[str] = Counter()
    for chunk in chunks:
        freq.update(tokenize(chunk.text))
    candidates: list[tuple[float, str, Chunk]] = []
    for position, chunk in enumerate(chunks):
        for sentence in split_sentences(chunk.text):
            terms = tokenize(sentence)
            if len(terms) < 5:
                continue
            score = sum(freq[t] for t in set(terms)) / (len(terms) ** 0.5)
            if position < 3:
                score *= 1.15  # introductions usually carry the main idea
            candidates.append((score, sentence, chunk))
    if not candidates:
        first = chunks[0]
        return f"- {markdown_escape(first.text[:400].strip())} {first.citation}"
    candidates.sort(key=lambda c: c[0], reverse=True)
    lines, used, per_page = [], set(), defaultdict(int)
    for _, sentence, chunk in candidates:
        key = sentence.lower()[:80]
        page_key = (chunk.source, chunk.page)
        if key in used or per_page[page_key] >= 2:
            continue
        used.add(key)
        per_page[page_key] += 1
        lines.append(f"- {markdown_escape(sentence)} {chunk.citation}")
        if len(lines) >= max_points:
            break
    return "\n".join(lines)


def chat_to_markdown(messages: list[dict], document_names: list[str] | None = None) -> str:
    lines = ["# AI PDF Assistant — chat export", ""]
    if document_names:
        lines.append("Documents: " + ", ".join(markdown_escape(n) for n in document_names))
        lines.append("")
    for message in messages:
        role = "You" if message.get("role") == "user" else "Assistant"
        lines.append(f"## {role}")
        lines.append("")
        lines.append(str(message.get("content", "")).strip())
        sources = message.get("sources") or []
        if sources:
            lines.append("")
            lines.append("Sources:")
            for source in sources:
                lines.append(f"- {markdown_escape(source['file'])}, page {source['page']}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"
