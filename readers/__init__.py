"""Modelos de dados comuns, exceções e despachante de leitura de documentos."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal


class ReaderError(Exception):
    """Erro base para falhas na leitura de arquivos."""


class CorruptedFileError(ReaderError):
    """Levantada quando o arquivo está corrompido ou ilegível."""


class ArticleNotFoundError(ReaderError):
    """Levantada quando um artigo solicitado não existe no arquivo ZIM."""


class MissingDependencyError(Exception):
    """Levantada quando uma biblioteca ou ferramenta externa obrigatória está ausente."""


class TranslationError(Exception):
    """Levantada quando ocorre uma falha crítica na configuração ou execução da tradução."""


@dataclass
class TextBlock:
    """Bloco estruturado de texto pertencente a um documento.

    Args:
        kind: Tipo do bloco ("heading" ou "paragraph").
        text: Conteúdo textual limpo do bloco.
        level: Nível hierárquico do título (1..6 para headings, 0 para parágrafos).
    """

    kind: Literal["heading", "paragraph"]
    text: str
    level: int = 0


@dataclass
class Document:
    """Representação normalizada de um artigo ou arquivo de entrada."""

    title: str
    blocks: list[TextBlock] = field(default_factory=list)
    source_path: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


SUPPORTED_TEXT_EXTENSIONS = {".txt", ".md", ".markdown"}
SUPPORTED_EXTENSIONS = SUPPORTED_TEXT_EXTENSIONS | {".pdf", ".zim"}


def read_document(
    path: str | Path,
    *,
    article_title: str | None = None,
    ocr_lang: str = "eng",
) -> Document:
    """Lê um único documento de acordo com a extensão do arquivo.

    Para arquivos ``.zim``, exige ``article_title`` (para ler vários artigos,
    utilize :class:`readers.zim_reader.ZimReader`).
    """
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Arquivo não encontrado: {file_path}")

    ext = file_path.suffix.lower()
    if ext in SUPPORTED_TEXT_EXTENSIONS:
        from .text_reader import read_text_file

        return read_text_file(file_path)

    if ext == ".pdf":
        from .pdf_reader import read_pdf_file

        return read_pdf_file(file_path, ocr_lang=ocr_lang)

    if ext == ".zim":
        from .zim_reader import ZimReader

        if not article_title:
            raise ValueError(
                "Para arquivos .zim, informe 'article_title' ou utilize ZimReader diretamente."
            )
        reader = ZimReader(file_path)
        return reader.find_article(article_title)

    raise ReaderError(
        f"Formato não suportado '{ext}'. Formatos aceitos: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
    )


__all__ = [
    "ArticleNotFoundError",
    "CorruptedFileError",
    "Document",
    "MissingDependencyError",
    "ReaderError",
    "SUPPORTED_EXTENSIONS",
    "SUPPORTED_TEXT_EXTENSIONS",
    "TextBlock",
    "TranslationError",
    "read_document",
]
