"""PDF and plain-text SOP/manual extraction and sectioning helpers.

Extracts text cleanly from text-based PDFs via pypdf and splits uploaded manuals or
pasted plain text into addressable, citable passages preserving page/section locators.
"""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from pypdf import PdfReader


class UnreadableDocumentError(ValueError):
    """Raised when an uploaded PDF or text document contains no extractable text."""


@dataclass(frozen=True)
class ExtractedSection:
    """Previewable candidate passage parsed from a manual or SOP."""

    heading: str
    section_locator: str
    text: str
    channel_tags: Tuple[str, ...] = ()
    component_tags: Tuple[str, ...] = ()


_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s+.+|§\s*\d+(?:\.\d+)*.*|\d+(?:\.\d+)+\s+[A-Z].*|[A-Z][A-Z0-9\s/&-]{4,60}:?)$"
)
_SECTION_NUM_RE = re.compile(r"(§\s*\d+(?:\.\d+)*)")

_CHANNEL_KEYWORDS = {
    "temperature": (
        "temperature",
        "thermal",
        "overheat",
        "cooling",
        "airflow",
        "shroud",
        "louver",
        "°c",
        "celsius",
        "fan",
        "heat",
    ),
    "vibration": (
        "vibration",
        "bearing",
        "imbalance",
        "unbalance",
        "rotor",
        "lubrication",
        "alignment",
        "m/s",
        "mm/s",
        "oscillation",
    ),
    "rpm": ("rpm", "speed", "spindle", "rotation", "stall", "coast"),
    "current": (
        "current",
        "amp",
        "overload",
        "torque",
        "winding",
        "breaker",
        "phase",
        "feeder",
    ),
}

_COMPONENT_KEYWORDS = (
    "bearing",
    "cooling_fan",
    "shroud",
    "stator",
    "rotor",
    "spindle",
    "pump",
    "impeller",
    "seal",
    "compressor",
    "coupling",
)


def infer_tags(heading: str, text: str) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Infer conservative channel and component tags from passage prose."""
    combined = f"{heading} {text}".lower()
    channels: List[str] = []
    for channel, words in _CHANNEL_KEYWORDS.items():
        if any(w in combined for w in words):
            channels.append(channel)
    components = [c for c in _COMPONENT_KEYWORDS if c.replace("_", " ") in combined or c in combined]
    return tuple(channels), tuple(components)


def _chunk_long_text(text: str, max_chars: int = 650) -> List[str]:
    clean = re.sub(r"[ \t]+", " ", text).strip()
    if len(clean) <= max_chars:
        return [clean] if clean else []

    sentences = re.split(r"(?<=[.!?])\s+", clean)
    chunks: List[str] = []
    buf = ""
    for sent in sentences:
        if not sent:
            continue
        if buf and len(buf) + 1 + len(sent) > max_chars:
            chunks.append(buf.strip())
            buf = sent
        else:
            buf = f"{buf} {sent}".strip() if buf else sent
    if buf:
        chunks.append(buf.strip())
    return chunks


def extract_sections_from_text(
    text: str,
    *,
    page_number: Optional[int] = None,
    default_heading: str = "Procedure Section",
) -> List[ExtractedSection]:
    """Split extracted or pasted manual text into addressable sections."""
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(re.sub(r"\s+", "", normalized)) < 8:
        raise UnreadableDocumentError(
            "Document text is empty or too short to extract citable sections."
        )

    blocks = [b.strip() for b in re.split(r"\n\s*\n+", normalized) if b.strip()]
    sections: List[ExtractedSection] = []
    current_heading = default_heading
    sec_index = 0

    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue

        body_lines = lines
        if len(lines) == 1 and _HEADING_RE.match(lines[0]) and len(blocks) > 1:
            current_heading = lines[0].lstrip("# ").rstrip(":")
            continue
        if len(lines) > 1 and _HEADING_RE.match(lines[0]):
            current_heading = lines[0].lstrip("# ").rstrip(":")
            body_lines = lines[1:]

        body_text = " ".join(body_lines).strip()
        if len(re.sub(r"\s+", "", body_text)) < 8:
            continue

        m_sec = _SECTION_NUM_RE.search(current_heading) or _SECTION_NUM_RE.search(body_text)
        for chunk in _chunk_long_text(body_text):
            sec_index += 1
            if m_sec:
                loc_part = re.sub(r"\s+", "", m_sec.group(1))
            else:
                loc_part = f"Section {sec_index}"
            locator = f"Page {page_number} · {loc_part}" if page_number is not None else loc_part
            ch_tags, comp_tags = infer_tags(current_heading, chunk)
            sections.append(
                ExtractedSection(
                    heading=current_heading,
                    section_locator=locator,
                    text=chunk,
                    channel_tags=ch_tags,
                    component_tags=comp_tags,
                )
            )

    if not sections:
        raise UnreadableDocumentError(
            "No usable paragraphs could be extracted from the supplied text."
        )
    return sections


def extract_sections_from_pdf(
    pdf_bytes: bytes,
    *,
    filename: str = "",
) -> Tuple[List[ExtractedSection], int]:
    """Extract text page by page from a text-based PDF; reject scanned/image-only PDFs."""
    if not pdf_bytes:
        raise UnreadableDocumentError("Uploaded PDF file is empty.")

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except Exception as exc:
        raise UnreadableDocumentError(
            f"Unable to read PDF '{filename or 'upload.pdf'}'. Confirm it is a valid text-based PDF or paste the text directly."
        ) from exc

    if getattr(reader, "is_encrypted", False):
        try:
            if not reader.decrypt(""):
                raise UnreadableDocumentError(
                    "Uploaded PDF is password-protected or encrypted and cannot be extracted."
                )
        except UnreadableDocumentError:
            raise
        except Exception as exc:
            raise UnreadableDocumentError(
                "Uploaded PDF is encrypted and cannot be extracted."
            ) from exc

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise UnreadableDocumentError("Uploaded PDF contains zero pages.")

    all_sections: List[ExtractedSection] = []
    extracted_char_count = 0
    for idx, page in enumerate(reader.pages, 1):
        try:
            page_text = (page.extract_text() or "").strip()
        except Exception:
            page_text = ""
        non_ws = len(re.sub(r"\s+", "", page_text))
        extracted_char_count += non_ws
        if non_ws >= 8:
            page_sections = extract_sections_from_text(
                page_text,
                page_number=idx,
                default_heading=f"Page {idx} Excerpt",
            )
            all_sections.extend(page_sections)

    if extracted_char_count < 10 or not all_sections:
        raise UnreadableDocumentError(
            f"No extractable text was found across {total_pages} page(s) of '{filename or 'uploaded PDF'}'. "
            "Scanned or image-only PDFs cannot be indexed without OCR; upload a text-based PDF or paste the SOP text directly."
        )

    return all_sections, total_pages


def decode_pdf_base64(pdf_base64: str) -> bytes:
    """Decode raw or data-URL base64 PDF payloads safely."""
    raw = (pdf_base64 or "").strip()
    if raw.startswith("data:"):
        _, _, raw = raw.partition(",")
    try:
        return base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise UnreadableDocumentError("Invalid base64 encoding for uploaded PDF file.") from exc


def extract_document_sections(
    *,
    pdf_bytes: Optional[bytes] = None,
    pdf_base64: Optional[str] = None,
    raw_text: Optional[str] = None,
    filename: str = "",
) -> Tuple[List[ExtractedSection], int]:
    """Unified extraction entry point returning (sections, page_count)."""
    if pdf_bytes is None and pdf_base64:
        pdf_bytes = decode_pdf_base64(pdf_base64)
    if pdf_bytes is not None:
        return extract_sections_from_pdf(pdf_bytes, filename=filename)
    if raw_text is not None:
        return extract_sections_from_text(raw_text), 1
    raise UnreadableDocumentError("Provide either a text-based PDF file or pasted SOP text.")
