"""Testes unitários para translator.py."""

from __future__ import annotations

import logging
import sys
import types

import pytest

from readers import Document, TextBlock, TranslationError
from translator import OfflineTranslator, chunk_text


def test_chunk_text_short_and_sentence_boundaries():
    short = "One short sentence."
    assert chunk_text(short, max_chars=100) == [short]

    text = "First sentence is short. Second sentence is also short. Third sentence fits next."
    chunks = chunk_text(text, max_chars=55)
    assert len(chunks) == 2
    assert all(len(c) <= 55 for c in chunks)
    assert " ".join(chunks) == text


def test_chunk_text_oversized_single_sentence():
    long_sentence = "word " * 40
    chunks = chunk_text(long_sentence.strip(), max_chars=30)
    assert len(chunks) > 1
    assert all(len(c) <= 30 for c in chunks)
    assert " ".join(chunks) == long_sentence.strip()


def test_translate_document_preserves_order_and_structure():
    doc = Document(
        title="Solar System",
        blocks=[
            TextBlock(kind="heading", text="Solar System", level=1),
            TextBlock(kind="paragraph", text="First sentence. Second sentence.", level=0),
            TextBlock(kind="heading", text="Planets", level=2),
            TextBlock(kind="paragraph", text="Earth orbits the Sun.", level=0),
        ],
    )

    progress_updates: list[tuple[int, int]] = []
    translator = OfflineTranslator(
        "en",
        "pt",
        max_chunk_chars=25,
        _translate_fn=lambda text: f"[PT] {text}",
    )

    translated = translator.translate_document(
        doc, progress_callback=lambda done, total: progress_updates.append((done, total))
    )

    assert translated.title == "[PT] Solar System"
    assert [(b.kind, b.level) for b in translated.blocks] == [
        ("heading", 1),
        ("paragraph", 0),
        ("heading", 2),
        ("paragraph", 0),
    ]
    assert translated.blocks[0].text == "[PT] Solar System"
    assert "[PT] First sentence." in translated.blocks[1].text
    assert "[PT] Second sentence." in translated.blocks[1].text
    assert translated.blocks[2].text == "[PT] Planets"
    assert translated.blocks[3].text == "[PT] Earth orbits the Sun."
    assert translated.metadata["failed_blocks"] == 0
    assert progress_updates == [(1, 4), (2, 4), (3, 4), (4, 4)]


def test_translate_block_failure_keeps_original_and_continues(caplog):
    doc = Document(
        title="Title",
        blocks=[
            TextBlock(kind="paragraph", text="Good first paragraph.", level=0),
            TextBlock(kind="paragraph", text="Trigger FAIL here.", level=0),
            TextBlock(kind="paragraph", text="Good third paragraph.", level=0),
        ],
    )

    def flaky_translate(text: str) -> str:
        if "FAIL" in text:
            raise RuntimeError("Simulated model failure")
        return f"OK: {text}"

    translator = OfflineTranslator("en", "pt", _translate_fn=flaky_translate)
    with caplog.at_level(logging.ERROR):
        translated = translator.translate_document(doc)

    assert translated.title == "OK: Title"
    assert translated.blocks[0].text == "OK: Good first paragraph."
    assert translated.blocks[1].text == "Trigger FAIL here."
    assert translated.blocks[2].text == "OK: Good third paragraph."
    assert translated.metadata["failed_blocks"] == 1
    assert translated.metadata["failed_chunks"] == 1
    assert any("Mantendo trecho original" in rec.message for rec in caplog.records)


def test_offline_mode_without_installed_package_raises(monkeypatch):
    fake_pkg = types.ModuleType("argostranslate.package")
    fake_tr = types.ModuleType("argostranslate.translate")
    fake_tr.get_installed_languages = lambda: []
    fake_argos = types.ModuleType("argostranslate")
    fake_argos.package = fake_pkg
    fake_argos.translate = fake_tr

    monkeypatch.setitem(sys.modules, "argostranslate", fake_argos)
    monkeypatch.setitem(sys.modules, "argostranslate.package", fake_pkg)
    monkeypatch.setitem(sys.modules, "argostranslate.translate", fake_tr)

    translator = OfflineTranslator("en", "pt", auto_download=False)
    with pytest.raises(TranslationError, match="offline"):
        translator.ensure_language_package()


def test_auto_download_warns_internet_once(monkeypatch):
    notices: list[str] = []
    installed_calls = []

    class FakeTranslation:
        def translate(self, text: str) -> str:
            return f"TRAD:{text}"

    class FakeLang:
        def __init__(self, code: str, has_translation: bool):
            self.code = code
            self._has = has_translation

        def get_translation(self, other):
            return FakeTranslation() if self._has else None

    state = {"installed": False}

    class FakeAvailPkg:
        from_code = "en"
        to_code = "pt"

        def download(self):
            return "fake.argosmodel"

    fake_pkg = types.ModuleType("argostranslate.package")
    fake_pkg.update_package_index = lambda: None
    fake_pkg.get_available_packages = lambda: [FakeAvailPkg()]

    def fake_install(path):
        installed_calls.append(path)
        state["installed"] = True

    fake_pkg.install_from_path = fake_install

    fake_tr = types.ModuleType("argostranslate.translate")
    fake_tr.get_installed_languages = lambda: (
        [FakeLang("en", True), FakeLang("pt", True)] if state["installed"] else []
    )

    fake_argos = types.ModuleType("argostranslate")
    fake_argos.package = fake_pkg
    fake_argos.translate = fake_tr

    monkeypatch.setitem(sys.modules, "argostranslate", fake_argos)
    monkeypatch.setitem(sys.modules, "argostranslate.package", fake_pkg)
    monkeypatch.setitem(sys.modules, "argostranslate.translate", fake_tr)

    translator = OfflineTranslator("en", "pt", status_callback=notices.append)
    result, failures = translator.translate_text("Hello world.")
    assert failures == 0
    assert result == "TRAD:Hello world."
    assert installed_calls == ["fake.argosmodel"]
    assert any("internet" in msg.lower() and "100% offline" in msg.lower() for msg in notices)
