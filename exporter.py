"""Exportação de documentos traduzidos para .txt, .md e .docx."""

from __future__ import annotations

import os
import re
from pathlib import Path

from readers import Document, MissingDependencyError, TextBlock

SUPPORTED_EXPORT_FORMATS = {"txt", "md", "docx"}


def get_default_output_dir() -> Path:
    """Retorna a pasta padrão de saída em Documentos/Traducoes Offline."""
    docs_dir: Path | None = None
    if os.name == "nt":
        try:
            import ctypes
            import ctypes.wintypes

            buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
            # CSIDL_PERSONAL (5) = pasta Documentos do usuário
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:
                docs_dir = Path(buf.value)
        except Exception:
            docs_dir = None

    if docs_dir is None:
        docs_dir = Path.home() / "Documents"

    return docs_dir / "Traducoes Offline"

_INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(title: str, max_length: int = 120) -> str:
    """Converte o título do documento em um nome de arquivo seguro no Windows e POSIX."""
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("_", title or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        cleaned = "untitled"

    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
        if not cleaned:
            cleaned = "untitled"

    if cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"

    return cleaned


def _blocks_without_duplicate_title(doc: Document) -> list[TextBlock]:
    blocks = list(doc.blocks)
    if (
        blocks
        and blocks[0].kind == "heading"
        and blocks[0].level <= 1
        and blocks[0].text.strip().lower() == (doc.title or "").strip().lower()
    ):
        return blocks[1:]
    return blocks


def _export_txt(doc: Document, out_path: Path) -> None:
    title = (doc.title or "Documento").strip()
    lines: list[str] = [title, "=" * len(title)]

    for block in _blocks_without_duplicate_title(doc):
        text = block.text.strip()
        if not text:
            continue
        lines.append("")
        lines.append(text)
        if block.kind == "heading":
            lines.append("-" * min(len(text), 60))

    content = "\n".join(lines).rstrip() + "\n"
    out_path.write_text(content, encoding="utf-8")


def _export_markdown(doc: Document, out_path: Path) -> None:
    title = (doc.title or "Documento").strip()
    parts: list[str] = [f"# {title}"]

    for block in _blocks_without_duplicate_title(doc):
        text = block.text.strip()
        if not text:
            continue
        if block.kind == "heading":
            level = max(1, min(int(block.level or 2), 6))
            parts.append(f"{'#' * level} {text}")
        else:
            parts.append(text)

    content = "\n\n".join(parts).rstrip() + "\n"
    out_path.write_text(content, encoding="utf-8")


def _export_docx(doc: Document, out_path: Path) -> None:
    try:
        import docx  # type: ignore
    except ImportError as exc:
        raise MissingDependencyError(
            "A biblioteca python-docx não está instalada. Instale com: pip install python-docx"
        ) from exc

    docx_doc = docx.Document()
    title = (doc.title or "Documento").strip()
    docx_doc.add_heading(title, level=0)

    for block in _blocks_without_duplicate_title(doc):
        text = block.text.strip()
        if not text:
            continue
        if block.kind == "heading":
            level = max(1, min(int(block.level or 1), 4))
            docx_doc.add_heading(text, level=level)
        else:
            docx_doc.add_paragraph(text)

    docx_doc.save(str(out_path))


def _resolve_output_path(
    output_dir: Path, base_name: str, fmt: str, overwrite: bool
) -> Path:
    candidate = output_dir / f"{base_name}.{fmt}"
    if overwrite or not candidate.exists():
        return candidate

    index = 2
    while True:
        numbered = output_dir / f"{base_name}_{index}.{fmt}"
        if not numbered.exists():
            return numbered
        index += 1


def export_document(
    doc: Document,
    output_dir: str | Path,
    fmt: str = "md",
    overwrite: bool = True,
) -> Path:
    """Exporta um :class:`Document` para ``.txt``, ``.md`` ou ``.docx``.

    Args:
        doc: Documento traduzido (ou original) a ser gravado em disco.
        output_dir: Diretório de destino. Será criado se não existir.
        fmt: Formato de saída (``"txt"``, ``"md"`` ou ``"docx"``).
        overwrite: Se ``False``, gera sufixo numérico em caso de colisão de nome.

    Returns:
        Caminho do arquivo gerado.
    """
    normalized_fmt = fmt.strip().lower().lstrip(".")
    if normalized_fmt not in SUPPORTED_EXPORT_FORMATS:
        raise ValueError(
            f"Formato de exportação inválido '{fmt}'. "
            f"Escolha entre: {', '.join(sorted(SUPPORTED_EXPORT_FORMATS))}."
        )

    dest_dir = Path(output_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    filename_stem = sanitize_filename(doc.title)
    out_path = _resolve_output_path(dest_dir, filename_stem, normalized_fmt, overwrite)

    if normalized_fmt == "txt":
        _export_txt(doc, out_path)
    elif normalized_fmt == "md":
        _export_markdown(doc, out_path)
    else:
        _export_docx(doc, out_path)

    return out_path
