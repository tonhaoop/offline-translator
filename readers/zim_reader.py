"""Leitor de arquivos ZIM (Kiwix/Wikipedia) com python-libzim e BeautifulSoup."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Iterator

from bs4 import BeautifulSoup

from . import (
    ArticleNotFoundError,
    CorruptedFileError,
    Document,
    MissingDependencyError,
    TextBlock,
)

logger = logging.getLogger(__name__)

_NOISE_TAGS = ("script", "style", "noscript", "nav", "footer", "aside")
_NOISE_SELECTORS = (
    ".navbox",
    ".vertical-navbox",
    ".infobox",
    ".mw-editsection",
    "sup.reference",
    ".reflist",
    ".references",
    ".catlinks",
    ".printfooter",
    ".toc",
    "#toc",
)
_BLOCK_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li")


def _import_libzim_archive():
    try:
        from libzim.reader import Archive  # type: ignore

        return Archive
    except ImportError as exc:
        raise MissingDependencyError(
            "A biblioteca python-libzim não está instalada. Instale com: pip install libzim"
        ) from exc


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _decode_item_html(content: Any) -> str:
    raw = bytes(content)
    for encoding in ("utf-8", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def html_to_document(
    html: str,
    fallback_title: str = "",
    source_path: str = "",
    metadata: dict[str, Any] | None = None,
) -> Document:
    """Converte HTML de um artigo ZIM em :class:`Document` limpo.

    Remove scripts, estilos, caixas de navegação/infobox, referências e rodapés,
    preservando títulos de seção (``h1``–``h6``) e parágrafos em ordem.
    """
    try:
        soup = BeautifulSoup(html, "lxml")
    except Exception:
        soup = BeautifulSoup(html, "html.parser")

    for tag_name in _NOISE_TAGS:
        for element in soup.find_all(tag_name):
            element.decompose()

    for selector in _NOISE_SELECTORS:
        for element in soup.select(selector):
            element.decompose()

    for br in soup.find_all("br"):
        br.replace_with(" ")

    h1_tag = soup.find("h1")
    h1_text = _normalize_whitespace(h1_tag.get_text()) if h1_tag else ""
    title_tag = soup.find("title")
    title_tag_text = _normalize_whitespace(title_tag.get_text()) if title_tag else ""
    title = h1_text or fallback_title.strip() or title_tag_text or "artigo"

    root = soup.body if soup.body is not None else soup
    blocks: list[TextBlock] = []

    for tag in root.find_all(_BLOCK_TAGS):
        tag_name = tag.name.lower()
        if tag_name == "li" and tag.find(["p", "h1", "h2", "h3", "h4", "h5", "h6"]):
            continue

        text = _normalize_whitespace(tag.get_text())
        if not text:
            continue

        if tag_name.startswith("h") and len(tag_name) == 2 and tag_name[1].isdigit():
            level = int(tag_name[1])
            blocks.append(TextBlock(kind="heading", text=text, level=level))
        else:
            blocks.append(TextBlock(kind="paragraph", text=text, level=0))

    meta = dict(metadata or {})
    meta.setdefault("format", "zim")
    return Document(title=title, blocks=blocks, source_path=source_path, metadata=meta)


class ZimReader:
    """Leitor para arquivos ``.zim`` do Kiwix usando ``python-libzim``."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"Arquivo ZIM não encontrado: {self.path}")
        if not self.path.is_file():
            raise CorruptedFileError(f"O caminho informado não é um arquivo válido: {self.path}")

        Archive = _import_libzim_archive()
        try:
            self._archive = Archive(str(self.path))
        except Exception as exc:
            raise CorruptedFileError(
                f"Não foi possível abrir o arquivo ZIM '{self.path}' (corrompido ou inválido): {exc}"
            ) from exc

    def __enter__(self) -> "ZimReader":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def close(self) -> None:
        """Libera a referência ao arquivo ZIM."""
        self._archive = None

    def _require_archive(self):
        if self._archive is None:
            raise RuntimeError("ZimReader já foi fechado.")
        return self._archive

    def _iter_html_entries(self):
        archive = self._require_archive()
        use_title_index = getattr(archive, "article_count", 0) > 0
        iterator = archive.iter_by_title() if use_title_index else archive.iter_by_path()

        for entry in iterator:
            try:
                if entry.is_redirect:
                    continue
                item = entry.get_item()
                mimetype = str(getattr(item, "mimetype", "")).lower()
                if "html" not in mimetype:
                    continue
                yield entry, item
            except Exception as exc:
                logger.warning("Entrada ZIM ignorada por erro de leitura: %s", exc)
                continue

    def _entry_to_document(self, entry, item=None) -> Document:
        resolved = entry.get_redirect_entry() if entry.is_redirect else entry
        item_obj = item if item is not None else resolved.get_item()
        mimetype = str(getattr(item_obj, "mimetype", "")).lower()
        if "html" not in mimetype:
            raise CorruptedFileError(
                f"A entrada '{resolved.title}' ({resolved.path}) não é HTML (mimetype: {mimetype})."
            )
        html = _decode_item_html(item_obj.content)
        entry_title = str(resolved.title or resolved.path).strip()
        return html_to_document(
            html,
            fallback_title=entry_title,
            source_path=str(self.path),
            metadata={"format": "zim", "zim_path": str(resolved.path), "zim_title": entry_title},
        )

    def list_articles(
        self, query: str | None = None, limit: int | None = None
    ) -> list[str]:
        """Lista os títulos dos artigos HTML contidos no arquivo ZIM."""
        needle = query.strip().lower() if query else None
        titles: list[str] = []

        for entry, _item in self._iter_html_entries():
            title = str(entry.title or entry.path).strip()
            if not title:
                continue
            if needle and needle not in title.lower():
                continue
            titles.append(title)
            if limit is not None and len(titles) >= limit:
                break

        return titles

    def find_article(self, title: str) -> Document:
        """Busca e extrai um artigo por título (exato ou insensível a maiúsculas)."""
        target = title.strip()
        if not target:
            raise ArticleNotFoundError("O título do artigo para busca não pode estar vazio.")

        archive = self._require_archive()

        if archive.has_entry_by_title(target):
            entry = archive.get_entry_by_title(target)
            return self._entry_to_document(entry)

        if archive.has_entry_by_path(target):
            entry = archive.get_entry_by_path(target)
            return self._entry_to_document(entry)

        target_lower = target.lower()
        for entry, item in self._iter_html_entries():
            entry_title = str(entry.title or "").strip()
            entry_path = str(entry.path or "").strip()
            if entry_title.lower() == target_lower or entry_path.lower() == target_lower:
                return self._entry_to_document(entry, item=item)

        raise ArticleNotFoundError(
            f"Artigo '{title}' não encontrado no arquivo ZIM '{self.path.name}'."
        )

    def iter_articles(
        self, limit: int | None = None, query: str | None = None
    ) -> Iterator[Document]:
        """Itera sobre todos os artigos HTML válidos do arquivo ZIM."""
        needle = query.strip().lower() if query else None
        count = 0

        for entry, item in self._iter_html_entries():
            entry_title = str(entry.title or entry.path).strip()
            if needle and needle not in entry_title.lower():
                continue
            try:
                doc = self._entry_to_document(entry, item=item)
            except Exception as exc:
                logger.error(
                    "Falha ao processar o artigo ZIM '%s': %s", entry_title, exc
                )
                continue

            yield doc
            count += 1
            if limit is not None and count >= limit:
                break
