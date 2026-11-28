import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

SUPPORTED = {".txt", ".md", ".pdf"}


@dataclass
class Chunk:
    doc: str
    page: int
    idx: int
    text: str

    def to_dict(self) -> dict:
        return {"doc": self.doc, "page": self.page, "idx": self.idx, "text": self.text}


def _read_pdf(path: Path) -> list[tuple[int, str]]:
    reader = PdfReader(str(path))
    pages = []
    for number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append((number, text))
    return pages


def _read_text(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8", errors="ignore").strip()
    return [(1, text)] if text else []


def _sliding(text: str, size: int, overlap: int) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + size
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
    return chunks


def split_text(text: str, size: int = 400, overlap: int = 80) -> list[str]:
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    for paragraph in paragraphs:
        paragraph = " ".join(paragraph.split())
        if not paragraph:
            continue
        if len(paragraph) <= size:
            chunks.append(paragraph)
        else:
            chunks.extend(_sliding(paragraph, size, overlap))
    return chunks


def build_chunks(data_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    if not data_dir.exists():
        return chunks
    for path in sorted(data_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED:
            continue
        try:
            pages = _read_pdf(path) if path.suffix.lower() == ".pdf" else _read_text(path)
        except Exception as exc:
            print(f"[ingest] 跳过 {path.name}: {exc}")
            continue
        for page_number, page_text in pages:
            for i, piece in enumerate(split_text(page_text)):
                chunks.append(Chunk(doc=path.name, page=page_number, idx=i, text=piece))
    return chunks
