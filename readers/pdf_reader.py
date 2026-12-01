"""Leitor de arquivos PDF com PyMuPDF e fallback opcional de OCR via Tesseract."""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Any

from . import CorruptedFileError, Document, MissingDependencyError, TextBlock

logger = logging.getLogger(__name__)

_MIN_SELECTABLE_CHARS = 20


def _import_pymupdf():
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore

            return pymupdf
        except ImportError as exc:
            raise MissingDependencyError(
                "A biblioteca PyMuPDF não está instalada. Instale com: pip install PyMuPDF"
            ) from exc


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _weighted_median_font_size(span_stats: list[tuple[float, int]]) -> float:
    """Calcula a mediana ponderada pelo número de caracteres para detectar texto corpo."""
    if not span_stats:
        return 12.0
    ordered = sorted(span_stats, key=lambda item: item[0])
    total_weight = sum(weight for _, weight in ordered)
    if total_weight <= 0:
        return ordered[len(ordered) // 2][0]

    midpoint = total_weight / 2.0
    cumulative = 0
    for size, weight in ordered:
        cumulative += weight
        if cumulative >= midpoint:
            return size
    return ordered[-1][0]


def _extract_selectable_blocks(pdf_doc: Any) -> list[TextBlock]:
    """Extrai blocos de texto estruturados (títulos e parágrafos) via PyMuPDF."""
    raw_blocks: list[tuple[str, float, bool]] = []
    span_stats: list[tuple[float, int]] = []

    for page in pdf_doc:
        page_dict = page.get_text("dict")
        for block in page_dict.get("blocks", []):
            if block.get("type", 0) != 0:
                continue

            parts: list[str] = []
            max_size = 0.0
            char_total = 0
            bold_chars = 0

            for line in block.get("lines", []):
                line_parts: list[str] = []
                for span in line.get("spans", []):
                    span_text = span.get("text", "")
                    if not span_text or not span_text.strip():
                        continue
                    line_parts.append(span_text)
                    size = float(span.get("size", 12.0))
                    weight = len(span_text.strip())
                    span_stats.append((size, weight))
                    if size > max_size:
                        max_size = size
                    char_total += weight

                    flags = int(span.get("flags", 0))
                    font_name = str(span.get("font", "")).lower()
                    if (flags & 16) or "bold" in font_name:
                        bold_chars += weight

                if line_parts:
                    parts.append("".join(line_parts))

            text = _normalize_whitespace(" ".join(parts))
            if text:
                is_mostly_bold = char_total > 0 and (bold_chars / char_total) >= 0.8
                raw_blocks.append((text, max_size, is_mostly_bold))

    if not raw_blocks:
        return []

    body_size = _weighted_median_font_size(span_stats)
    blocks: list[TextBlock] = []

    for text, max_size, is_mostly_bold in raw_blocks:
        if max_size >= body_size * 1.2 and len(text) <= 180:
            if max_size >= body_size * 1.6:
                level = 1
            elif max_size >= body_size * 1.3:
                level = 2
            else:
                level = 3
            blocks.append(TextBlock(kind="heading", text=text, level=level))
        elif is_mostly_bold and len(text) <= 100 and not text.endswith((".", "!", "?")):
            blocks.append(TextBlock(kind="heading", text=text, level=3))
        else:
            blocks.append(TextBlock(kind="paragraph", text=text, level=0))

    return blocks


def _run_ocr_fallback(pdf_doc: Any, ocr_lang: str) -> tuple[list[TextBlock], bool]:
    """Executa OCR com Tesseract se disponível no sistema."""
    tesseract_bin = shutil.which("tesseract")
    if not tesseract_bin:
        logger.warning(
            "Tesseract OCR não encontrado no PATH do sistema. "
            "Instale o Tesseract para habilitar OCR em PDFs escaneados."
        )
        return [], False

    try:
        import pytesseract  # type: ignore
        from PIL import Image  # type: ignore
    except ImportError:
        logger.warning(
            "Dependências Python de OCR (pytesseract/Pillow) ausentes; OCR ignorado."
        )
        return [], False

    blocks: list[TextBlock] = []
    for page_index, page in enumerate(pdf_doc, start=1):
        try:
            pix = page.get_pixmap(dpi=200, alpha=False)
            image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            raw_text = pytesseract.image_to_string(image, lang=ocr_lang)
        except Exception as exc:
            logger.error("Falha ao executar OCR na página %d: %s", page_index, exc)
            continue

        for chunk in re.split(r"\n\s*\n", raw_text):
            cleaned = _normalize_whitespace(chunk)
            if cleaned:
                blocks.append(TextBlock(kind="paragraph", text=cleaned, level=0))

    return blocks, True


def read_pdf_file(path: str | Path, ocr_lang: str = "eng") -> Document:
    """Lê um arquivo PDF extraindo texto selecionável ou recorrendo a OCR.

    Args:
        path: Caminho para o arquivo ``.pdf``.
        ocr_lang: Código de idioma do Tesseract (ex.: ``"eng"``, ``"por"``).

    Returns:
        Instância de :class:`Document` com título, blocos e metadados.

    Raises:
        FileNotFoundError: Se o arquivo não existir.
        CorruptedFileError: Se o PDF estiver corrompido, vazio de estrutura ou protegido.
        MissingDependencyError: Se o PyMuPDF não estiver instalado.
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")
    if not file_path.is_file():
        raise CorruptedFileError(f"O caminho informado não é um arquivo válido: {file_path}")

    pymupdf = _import_pymupdf()

    try:
        pdf_doc = pymupdf.open(str(file_path))
    except Exception as exc:
        raise CorruptedFileError(
            f"Não foi possível abrir o PDF '{file_path}' (arquivo corrompido ou inválido): {exc}"
        ) from exc

    try:
        if getattr(pdf_doc, "needs_pass", False):
            raise CorruptedFileError(
                f"O PDF '{file_path}' está protegido por senha e não pode ser lido."
            )

        page_count = len(pdf_doc)
        pdf_meta = getattr(pdf_doc, "metadata", None) or {}
        meta_title = _normalize_whitespace(str(pdf_meta.get("title") or ""))

        blocks = _extract_selectable_blocks(pdf_doc)
        total_chars = sum(len(re.sub(r"\s+", "", b.text)) for b in blocks)

        metadata: dict[str, Any] = {
            "format": "pdf",
            "pages": page_count,
            "scanned_pdf": False,
            "ocr_used": False,
            "ocr_needed": False,
        }

        if page_count >= 1 and total_chars < _MIN_SELECTABLE_CHARS:
            metadata["scanned_pdf"] = True
            logger.warning(
                "O PDF '%s' parece estar escaneado (sem texto selecionável extraível).",
                file_path.name,
            )
            ocr_blocks, ocr_ran = _run_ocr_fallback(pdf_doc, ocr_lang=ocr_lang)
            if ocr_ran:
                blocks = ocr_blocks
                metadata["ocr_used"] = True
                metadata["ocr_lang"] = ocr_lang
            else:
                metadata["ocr_needed"] = True

        first_heading = next(
            (b.text for b in blocks if b.kind == "heading" and b.level == 1),
            None,
        )
        title = meta_title or first_heading or file_path.stem or "documento"

        return Document(
            title=title,
            blocks=blocks,
            source_path=str(file_path),
            metadata=metadata,
        )
    finally:
        pdf_doc.close()
