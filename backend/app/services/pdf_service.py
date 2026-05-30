"""PDF helpers for the file-command pipeline.

Two-phase strategy: try text extraction first (fast, free, no AI cost),
fall back to rasterizing the first page as PNG for the vision model when
the PDF is image-based (scanned bill, photo-of-receipt-as-pdf).
"""

from __future__ import annotations

import io
import logging

import pypdf
import pypdfium2 as pdfium  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)

# Rasterization scale. 2x = ~150 DPI from a standard 72 DPI letter page
# — plenty for vision OCR and keeps the resulting PNG well under the
# vision endpoint's request size limits.
_RASTER_SCALE = 2.0


def extract_text(pdf_bytes: bytes) -> str:
    """Return all extractable text from the PDF, joined with newlines.

    Returns an empty string when the PDF has no extractable text layer
    (e.g. scanned images) — callers fall back to rasterization in that
    case. Per-page failures are logged and skipped rather than raised so
    a single bad page doesn't poison the whole extract.
    """
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    except Exception as exc:  # noqa: BLE001
        logger.warning("pypdf could not open PDF: %s", exc)
        return ""

    chunks: list[str] = []
    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception as exc:  # noqa: BLE001
            logger.warning("pypdf failed to extract page %d: %s", i, exc)
            continue
        text = text.strip()
        if text:
            chunks.append(text)
    return "\n\n".join(chunks).strip()


def rasterize_first_page_png(pdf_bytes: bytes) -> bytes:
    """Render page 1 of a PDF as PNG bytes.

    Used when text extraction returns nothing (scanned PDFs). Only the
    first page is rendered because the vision pipeline targets single-
    transaction documents — multi-page bank statements belong on the
    deferred CSV/import path.
    """
    pdf = pdfium.PdfDocument(io.BytesIO(pdf_bytes))
    if len(pdf) == 0:
        raise ValueError("PDF has no pages")

    try:
        page = pdf[0]
        bitmap = page.render(scale=_RASTER_SCALE)
        image = bitmap.to_pil()
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()
    finally:
        # Free the underlying C-level handles deterministically — pdfium
        # leaks file handles otherwise on busy servers.
        pdf.close()
