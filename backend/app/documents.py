import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .constants import TEXT_CHUNK_OVERLAP, TEXT_CHUNK_SIZE, WORD_NAMESPACE


class DocumentExtractionError(Exception):
    pass


@dataclass(frozen=True)
class TextChunk:
    chunk_index: int
    page_number: int | None
    text: str


def extract_pages(path: Path, extension: str) -> list[tuple[int | None, str]]:
    try:
        if extension == ".txt":
            return [(None, path.read_text(encoding="utf-8-sig"))]
        if extension == ".pdf":
            with path.open("rb") as pdf_file:
                reader = PdfReader(pdf_file)
                return [
                    (page_number, page.extract_text() or "")
                    for page_number, page in enumerate(reader.pages, start=1)
                ]
        if extension == ".docx":
            with zipfile.ZipFile(path) as document:
                root = ElementTree.fromstring(document.read("word/document.xml"))
            paragraphs = [
                "".join(node.text or "" for node in paragraph.iter(f"{WORD_NAMESPACE}t"))
                for paragraph in root.iter(f"{WORD_NAMESPACE}p")
            ]
            return [(None, "\n".join(paragraphs))]
    except (
        UnicodeDecodeError,
        PdfReadError,
        OSError,
        zipfile.BadZipFile,
        ElementTree.ParseError,
        DefusedXmlException,
        KeyError,
    ) as error:
        raise DocumentExtractionError("The document could not be read.") from error

    raise DocumentExtractionError("The document type is not supported.")


def chunk_pages(pages: list[tuple[int | None, str]]) -> list[TextChunk]:
    chunks = []
    for page_number, page_text in pages:
        normalized_text = re.sub(r"\s+", " ", page_text).strip()
        start = 0
        while start < len(normalized_text):
            end = min(start + TEXT_CHUNK_SIZE, len(normalized_text))
            if end < len(normalized_text):
                boundary = normalized_text.rfind(" ", start, end)
                if boundary > start:
                    end = boundary

            chunk_text = normalized_text[start:end].strip()
            if chunk_text:
                chunks.append(
                    TextChunk(
                        chunk_index=len(chunks),
                        page_number=page_number,
                        text=chunk_text,
                    )
                )

            if end >= len(normalized_text):
                break

            next_start = max(start + 1, end - TEXT_CHUNK_OVERLAP)
            next_boundary = normalized_text.find(" ", next_start, end)
            start = next_boundary + 1 if next_boundary >= 0 else next_start

    return chunks


def extract_and_chunk(path: Path, extension: str) -> list[TextChunk]:
    chunks = chunk_pages(extract_pages(path, extension))
    if not chunks:
        raise DocumentExtractionError(
            "No extractable text was found. Scanned PDFs require OCR, which is not supported."
        )
    return chunks
