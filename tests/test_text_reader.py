"""Testes unitários para readers/text_reader.py."""

from __future__ import annotations

import pytest

from readers import CorruptedFileError
from readers.text_reader import read_text_file


def test_read_utf8_txt(tmp_path):
    sample = tmp_path / "sample_utf8.txt"
    sample.write_text(
        "First paragraph line one.\nFirst paragraph line two.\n\nSecond paragraph with accents: ação, café.\n",
        encoding="utf-8",
    )

    doc = read_text_file(sample)
    assert doc.title == "sample_utf8"
    assert doc.metadata["encoding"] == "utf-8"
    assert len(doc.blocks) == 2
    assert doc.blocks[0].kind == "paragraph"
    assert doc.blocks[0].text == "First paragraph line one. First paragraph line two."
    assert "ação, café." in doc.blocks[1].text


def test_read_latin1_txt(tmp_path):
    sample = tmp_path / "latin1.txt"
    content = "Parágrafo único em português: coração, maçã, veículo.\n\nOutro bloco com crase à vista."
    sample.write_bytes(content.encode("latin-1"))

    doc = read_text_file(sample)
    assert doc.title == "latin1"
    assert doc.metadata["encoding"].lower() != "utf-8"
    assert len(doc.blocks) == 2
    assert "coração" in doc.blocks[0].text
    assert "à vista" in doc.blocks[1].text


def test_read_markdown_headings_and_paragraphs(tmp_path):
    sample = tmp_path / "article.md"
    sample.write_text(
        "# Main Article Title\n\n"
        "Introductory paragraph explaining the topic.\n\n"
        "## Background\n\n"
        "First background paragraph.\n"
        "Continued on next line.\n\n"
        "### Details ###\n\n"
        "- Item one\n"
        "- Item two\n",
        encoding="utf-8",
    )

    doc = read_text_file(sample)
    assert doc.title == "Main Article Title"
    assert [(b.kind, b.level, b.text) for b in doc.blocks] == [
        ("heading", 1, "Main Article Title"),
        ("paragraph", 0, "Introductory paragraph explaining the topic."),
        ("heading", 2, "Background"),
        ("paragraph", 0, "First background paragraph. Continued on next line."),
        ("heading", 3, "Details"),
        ("paragraph", 0, "- Item one"),
        ("paragraph", 0, "- Item two"),
    ]


def test_read_empty_file(tmp_path):
    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")

    doc = read_text_file(empty)
    assert doc.title == "empty"
    assert doc.blocks == []


def test_read_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_text_file(tmp_path / "does_not_exist.txt")


def test_read_binary_file_raises_corrupted(tmp_path):
    bad = tmp_path / "binary.txt"
    bad.write_bytes(b"PNG\x00\x01\x02\x03corrupt")

    with pytest.raises(CorruptedFileError):
        read_text_file(bad)
