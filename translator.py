"""Motor de tradução 100% offline baseado no Argos Translate."""

from __future__ import annotations

import logging
import re
from typing import Callable

from readers import Document, MissingDependencyError, TextBlock, TranslationError

logger = logging.getLogger(__name__)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")


def _split_oversized_sentence(sentence: str, max_chars: int) -> list[str]:
    """Divide uma única sentença longa por espaços respeitando ``max_chars``."""
    words = sentence.split()
    if not words:
        return []

    chunks: list[str] = []
    current_words: list[str] = []
    current_len = 0

    for word in words:
        if len(word) > max_chars:
            if current_words:
                chunks.append(" ".join(current_words))
                current_words = []
                current_len = 0
            for start in range(0, len(word), max_chars):
                chunks.append(word[start : start + max_chars])
            continue

        added_len = len(word) + (1 if current_words else 0)
        if current_len + added_len > max_chars:
            chunks.append(" ".join(current_words))
            current_words = [word]
            current_len = len(word)
        else:
            current_words.append(word)
            current_len += added_len

    if current_words:
        chunks.append(" ".join(current_words))
    return chunks


def chunk_text(text: str, max_chars: int = 1200) -> list[str]:
    """Divide um texto em blocos menores por parágrafo/sentença até ``max_chars``."""
    if max_chars <= 0:
        raise ValueError("max_chars deve ser maior que zero.")

    stripped = text.strip()
    if not stripped:
        return []
    if len(stripped) <= max_chars:
        return [stripped]

    chunks: list[str] = []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", stripped) if p.strip()]

    for paragraph in paragraphs:
        if len(paragraph) <= max_chars:
            chunks.append(paragraph)
            continue

        sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(paragraph) if s.strip()]
        current_sentences: list[str] = []
        current_len = 0

        for sentence in sentences:
            if len(sentence) > max_chars:
                if current_sentences:
                    chunks.append(" ".join(current_sentences))
                    current_sentences = []
                    current_len = 0
                chunks.extend(_split_oversized_sentence(sentence, max_chars))
                continue

            added_len = len(sentence) + (1 if current_sentences else 0)
            if current_len + added_len > max_chars:
                chunks.append(" ".join(current_sentences))
                current_sentences = [sentence]
                current_len = len(sentence)
            else:
                current_sentences.append(sentence)
                current_len += added_len

        if current_sentences:
            chunks.append(" ".join(current_sentences))

    return chunks


class OfflineTranslator:
    """Tradutor offline com download único inicial de pacotes Argos Translate."""

    def __init__(
        self,
        source_lang: str,
        target_lang: str,
        max_chunk_chars: int = 1200,
        auto_download: bool = True,
        status_callback: Callable[[str], None] | None = None,
        _translate_fn: Callable[[str], str] | None = None,
    ) -> None:
        self.source_lang = source_lang.strip().lower()
        self.target_lang = target_lang.strip().lower()
        if not self.source_lang or not self.target_lang:
            raise ValueError("Os códigos de idioma de origem e destino são obrigatórios.")
        if max_chunk_chars <= 0:
            raise ValueError("max_chunk_chars deve ser maior que zero.")

        self.max_chunk_chars = max_chunk_chars
        self.auto_download = auto_download
        self.status_callback = status_callback
        self._translate_fn = _translate_fn
        self._translation_obj = None

    def _notify(self, message: str) -> None:
        if self.status_callback is not None:
            logger.info(message)
            self.status_callback(message)
        else:
            logger.warning(message)

    @staticmethod
    def _import_argostranslate():
        try:
            import argostranslate.package as argos_package  # type: ignore
            import argostranslate.translate as argos_translate  # type: ignore

            for noisy_logger in ("argostranslate", "argostranslate.utils", "stanza"):
                logging.getLogger(noisy_logger).setLevel(logging.WARNING)
            return argos_package, argos_translate
        except ImportError as exc:
            raise MissingDependencyError(
                "A biblioteca argostranslate não está instalada. Instale com: pip install argostranslate"
            ) from exc

    def _find_installed_translation(self, argos_translate):
        installed_languages = argos_translate.get_installed_languages()
        from_lang = next(
            (lang for lang in installed_languages if lang.code == self.source_lang),
            None,
        )
        to_lang = next(
            (lang for lang in installed_languages if lang.code == self.target_lang),
            None,
        )
        if from_lang is not None and to_lang is not None:
            translation = from_lang.get_translation(to_lang)
            if translation is not None:
                return translation
        return None

    def ensure_language_package(self):
        """Garante que o pacote do par de idiomas esteja instalado para uso offline."""
        if self._translate_fn is not None:
            return None
        if self._translation_obj is not None:
            return self._translation_obj
        if self.source_lang == self.target_lang:
            return None

        argos_package, argos_translate = self._import_argostranslate()
        existing = self._find_installed_translation(argos_translate)
        if existing is not None:
            self._translation_obj = existing
            return existing

        if not self.auto_download:
            raise TranslationError(
                f"O pacote de idiomas '{self.source_lang} -> {self.target_lang}' não está instalado "
                "e o modo offline estrito (--offline) impede downloads. "
                "Execute uma vez com conexão à internet para baixar o modelo."
            )

        self._notify(
            f"Aviso: o pacote '{self.source_lang} -> {self.target_lang}' ainda não está instalado. "
            "Este passo inicial precisa de internet uma única vez para baixar e instalar o modelo; "
            "depois disso, todas as traduções funcionarão 100% offline."
        )

        try:
            argos_package.update_package_index()
            available = argos_package.get_available_packages()
        except Exception as exc:
            raise TranslationError(
                f"Não foi possível consultar o índice de modelos do Argos Translate "
                f"(verifique sua conexão com a internet na primeira execução): {exc}"
            ) from exc

        direct_pkg = next(
            (
                pkg
                for pkg in available
                if pkg.from_code == self.source_lang and pkg.to_code == self.target_lang
            ),
            None,
        )

        packages_to_install = []
        if direct_pkg is not None:
            packages_to_install.append(direct_pkg)
        elif self.source_lang != "en" and self.target_lang != "en":
            leg_a = next(
                (
                    pkg
                    for pkg in available
                    if pkg.from_code == self.source_lang and pkg.to_code == "en"
                ),
                None,
            )
            leg_b = next(
                (
                    pkg
                    for pkg in available
                    if pkg.from_code == "en" and pkg.to_code == self.target_lang
                ),
                None,
            )
            if leg_a is not None and leg_b is not None:
                packages_to_install.extend([leg_a, leg_b])

        if not packages_to_install:
            raise TranslationError(
                f"Par de idiomas '{self.source_lang} -> {self.target_lang}' não encontrado "
                "nos pacotes disponíveis do Argos Translate."
            )

        for pkg in packages_to_install:
            try:
                downloaded_path = pkg.download()
                argos_package.install_from_path(downloaded_path)
            except Exception as exc:
                raise TranslationError(
                    f"Falha ao baixar/instalar o pacote '{pkg.from_code} -> {pkg.to_code}': {exc}"
                ) from exc

        installed = self._find_installed_translation(argos_translate)
        if installed is None:
            raise TranslationError(
                f"Pacote instalado, mas a tradução '{self.source_lang} -> {self.target_lang}' "
                "não ficou disponível no Argos Translate."
            )

        self._translation_obj = installed
        return installed

    def _get_translate_fn(self) -> Callable[[str], str]:
        if self._translate_fn is not None:
            return self._translate_fn
        if self.source_lang == self.target_lang:
            return lambda text: text
        translation = self.ensure_language_package()
        return translation.translate

    def translate_text(self, text: str) -> tuple[str, int]:
        """Traduz um texto dividindo em blocos seguros e mantendo falhas com o original.

        Returns:
            Tupla ``(texto_traduzido, quantidade_de_chunks_que_falharam)``.
        """
        if not text or not text.strip():
            return text, 0

        translate_fn = self._get_translate_fn()
        chunks = chunk_text(text, max_chars=self.max_chunk_chars)
        if not chunks:
            return text, 0

        translated_parts: list[str] = []
        failed_chunks = 0

        for chunk in chunks:
            try:
                result = translate_fn(chunk)
                if not isinstance(result, str) or not result.strip():
                    raise ValueError("O motor retornou uma tradução vazia.")
                translated_parts.append(result.strip())
            except Exception as exc:
                logger.error(
                    "Erro ao traduzir bloco (%s -> %s): %s. Mantendo trecho original.",
                    self.source_lang,
                    self.target_lang,
                    exc,
                )
                translated_parts.append(chunk)
                failed_chunks += 1

        return " ".join(translated_parts), failed_chunks

    def translate_document(
        self,
        doc: Document,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> Document:
        """Traduz título e todos os blocos do documento preservando ordem e estrutura."""
        self._get_translate_fn()

        failed_chunks_total = 0
        failed_blocks_total = 0

        translated_title, title_failures = self.translate_text(doc.title)
        if title_failures > 0:
            failed_chunks_total += title_failures
            failed_blocks_total += 1
            logger.warning(
                "Falha parcial/total ao traduzir o título '%s'; mantendo original quando necessário.",
                doc.title,
            )

        translated_blocks: list[TextBlock] = []
        total_blocks = len(doc.blocks)

        for idx, block in enumerate(doc.blocks, start=1):
            try:
                translated_text, block_failures = self.translate_text(block.text)
                if block_failures > 0:
                    failed_chunks_total += block_failures
                    failed_blocks_total += 1
            except Exception as exc:
                logger.error(
                    "Erro inesperado ao traduzir bloco %d/%d: %s. Mantendo trecho original.",
                    idx,
                    total_blocks,
                    exc,
                )
                translated_text = block.text
                failed_blocks_total += 1

            translated_blocks.append(
                TextBlock(kind=block.kind, text=translated_text, level=block.level)
            )
            if progress_callback is not None:
                progress_callback(idx, total_blocks)

        new_metadata = dict(doc.metadata)
        new_metadata.update(
            {
                "source_lang": self.source_lang,
                "target_lang": self.target_lang,
                "failed_blocks": failed_blocks_total,
                "failed_chunks": failed_chunks_total,
            }
        )

        return Document(
            title=translated_title,
            blocks=translated_blocks,
            source_path=doc.source_path,
            metadata=new_metadata,
        )
