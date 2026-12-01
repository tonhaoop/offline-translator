"""Leitor de arquivos de texto (.txt) e Markdown (.md) com detecção de codificação."""

from __future__ import annotations

import re
from pathlib import Path

from charset_normalizer import from_bytes

from . import CorruptedFileError, Document, TextBlock

_ATX_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_LIST_ITEM_RE = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+)")
_WESTERN_EUROPEAN_LANGUAGES = {
    "Catalan",
    "Danish",
    "Dutch",
    "English",
    "Finnish",
    "French",
    "Galician",
    "German",
    "Icelandic",
    "Italian",
    "Norwegian",
    "Portuguese",
    "Spanish",
    "Swedish",
}
_WESTERN_ENCODINGS = {"cp1252", "latin_1", "iso8859_1", "iso8859_15"}


def _pick_best_match(matches):
    """Seleciona a melhor codificação evitando falsos positivos de cp1250 em idiomas ocidentais."""
    best = matches.best()
    if best is None:
        return None

    if (
        best.language in _WESTERN_EUROPEAN_LANGUAGES
        and best.encoding not in _WESTERN_ENCODINGS
        and best.encoding not in {"utf_8", "ascii"}
    ):
        for preferred in ("cp1252", "latin_1", "iso8859_15", "iso8859_1"):
            for candidate in matches:
                if candidate.encoding == preferred and candidate.chaos <= 0.15:
                    return candidate
    return best


def _decode_bytes(raw: bytes, file_path: Path) -> tuple[str, str]:
    """Decodifica bytes brutos detectando a codificação automaticamente."""
    if not raw:
        return "", "utf-8"

    if b"\x00" in raw:
        raise CorruptedFileError(
            f"O arquivo '{file_path}' contém bytes nulos e parece ser binário ou estar corrompido."
        )

    if raw.startswith(b"\xef\xbb\xbf"):
        try:
            return raw.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError as exc:
            raise CorruptedFileError(
                f"Falha ao decodificar '{file_path}' como UTF-8 com BOM: {exc}"
            ) from exc

    # Tenta UTF-8 estrito primeiro quando válido, pois textos curtos em UTF-8
    # podem ser ambiguamente classificados por detectores estatísticos.
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    match = _pick_best_match(from_bytes(raw))
    if match is not None and match.encoding:
        try:
            return str(match), match.encoding
        except (UnicodeDecodeError, LookupError):
            pass

    for fallback_encoding in ("cp1252", "latin-1"):
        try:
            return raw.decode(fallback_encoding), fallback_encoding
        except UnicodeDecodeError:
            continue

    raise CorruptedFileError(
        f"Não foi possível detectar uma codificação válida para '{file_path}'."
    )


def _parse_markdown(text: str, default_title: str) -> tuple[str, list[TextBlock]]:
    """Extrai títulos ATX e parágrafos de conteúdo Markdown preservando a ordem."""
    blocks: list[TextBlock] = []
    title: str | None = None
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            joined = " ".join(part.strip() for part in paragraph_lines if part.strip())
            if joined:
                blocks.append(TextBlock(kind="paragraph", text=joined, level=0))
            paragraph_lines.clear()

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            flush_paragraph()
            continue

        heading_match = _ATX_HEADING_RE.match(stripped)
        if heading_match:
            flush_paragraph()
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()
            if heading_text:
                if level == 1 and title is None:
                    title = heading_text
                blocks.append(TextBlock(kind="heading", text=heading_text, level=level))
            continue

        if _LIST_ITEM_RE.match(stripped):
            flush_paragraph()
            paragraph_lines.append(stripped)
            continue

        paragraph_lines.append(stripped)

    flush_paragraph()
    return (title or default_title), blocks


def _parse_plain_text(text: str, default_title: str) -> tuple[str, list[TextBlock]]:
    """Divide texto simples em blocos de parágrafos separados por linhas em branco."""
    blocks: list[TextBlock] = []
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            joined = " ".join(part.strip() for part in paragraph_lines if part.strip())
            if joined:
                blocks.append(TextBlock(kind="paragraph", text=joined, level=0))
            paragraph_lines.clear()

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            flush_paragraph()
        else:
            paragraph_lines.append(stripped)

    flush_paragraph()
    return default_title, blocks


def read_text_file(path: str | Path) -> Document:
    """Lê um arquivo ``.txt`` ou ``.md`` detectando automaticamente a codificação.

    Args:
        path: Caminho para o arquivo de texto ou Markdown.

    Returns:
        Instância de :class:`Document` com título e blocos estruturados.

    Raises:
        FileNotFoundError: Se o arquivo não existir.
        CorruptedFileError: Se o arquivo estiver ilegível, binário ou corrompido.
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")
    if not file_path.is_file():
        raise CorruptedFileError(f"O caminho informado não é um arquivo válido: {file_path}")

    try:
        raw = file_path.read_bytes()
    except OSError as exc:
        raise CorruptedFileError(f"Erro ao ler o arquivo '{file_path}': {exc}") from exc

    decoded, encoding = _decode_bytes(raw, file_path)
    normalized = decoded.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")

    ext = file_path.suffix.lower()
    default_title = file_path.stem or "documento"
    if ext in {".md", ".markdown"}:
        title, blocks = _parse_markdown(normalized, default_title)
    else:
        title, blocks = _parse_plain_text(normalized, default_title)

    return Document(
        title=title,
        blocks=blocks,
        source_path=str(file_path),
        metadata={"encoding": encoding, "format": ext.lstrip(".") or "txt"},
    )
