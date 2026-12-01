"""Testes unitários para readers/pdf_reader.py."""

from __future__ import annotations

import logging
import sys
import types

import pymupdf
import pytest

from readers import CorruptedFileError
from readers.pdf_reader import read_pdf_file


def _create_text_pdf(path, title: str = "Sample PDF Title"):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), title, fontsize=22)
    page.insert_text((72, 115), "Section One", fontsize=15)
    page.insert_text(
        (72, 145),
        "This is the first body paragraph with selectable text inside the PDF.",
        fontsize=11,
    )
    page.insert_text(
        (72, 175),
        "This is a second paragraph continuing the article content.",
        fontsize=11,
    )
    doc.set_metadata({"title": ""})
    doc.save(str(path))
    doc.close()


def _create_blank_scanned_pdf(path):
    doc = pymupdf.open()
    doc.new_page()
    doc.save(str(path))
    doc.close()


def test_read_selectable_pdf(tmp_path):
    pdf_path = tmp_path / "selectable.pdf"
    _create_text_pdf(pdf_path, title="Quantum Computing Intro")

    doc = read_pdf_file(pdf_path)
    assert doc.title == "Quantum Computing Intro"
    assert doc.metadata["pages"] == 1
    assert doc.metadata["scanned_pdf"] is False
    assert doc.metadata["ocr_used"] is False

    headings = [b for b in doc.blocks if b.kind == "heading"]
    paragraphs = [b for b in doc.blocks if b.kind == "paragraph"]
    assert any("Quantum Computing Intro" in h.text for h in headings)
    assert any("Section One" in h.text for h in headings)
    assert len(paragraphs) >= 1
    assert "first body paragraph" in " ".join(p.text for p in paragraphs)


def test_read_scanned_pdf_without_tesseract(tmp_path, monkeypatch, caplog):
    pdf_path = tmp_path / "scanned.pdf"
    _create_blank_scanned_pdf(pdf_path)

    monkeypatch.setattr("readers.pdf_reader.shutil.which", lambda _: None)

    with caplog.at_level(logging.WARNING):
        doc = read_pdf_file(pdf_path)

    assert doc.metadata["scanned_pdf"] is True
    assert doc.metadata["ocr_needed"] is True
    assert doc.metadata["ocr_used"] is False
    assert doc.blocks == []
    assert any("escaneado" in rec.message.lower() for rec in caplog.records)
    assert any("tesseract" in rec.message.lower() for rec in caplog.records)


def test_read_scanned_pdf_with_mocked_tesseract(tmp_path, monkeypatch):
    pdf_path = tmp_path / "scanned_ocr.pdf"
    _create_blank_scanned_pdf(pdf_path)

    monkeypatch.setattr(
        "readers.pdf_reader.shutil.which", lambda _: "C:\\Tesseract\\tesseract.exe"
    )
    fake_pytesseract = types.ModuleType("pytesseract")
    fake_pytesseract.image_to_string = (
        lambda img, lang="eng": "Scanned first paragraph.\n\nScanned second paragraph."
    )
    monkeypatch.setitem(sys.modules, "pytesseract", fake_pytesseract)

    doc = read_pdf_file(pdf_path, ocr_lang="por")
    assert doc.metadata["scanned_pdf"] is True
    assert doc.metadata["ocr_used"] is True
    assert doc.metadata["ocr_needed"] is False
    assert doc.metadata["ocr_lang"] == "por"
    assert [b.text for b in doc.blocks] == [
        "Scanned first paragraph.",
        "Scanned second paragraph.",
    ]


def test_read_corrupted_pdf_raises(tmp_path):
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"not a valid pdf header %garbage%")

    with pytest.raises(CorruptedFileError):
        read_pdf_file(bad_pdf)


def test_read_missing_pdf_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_pdf_file(tmp_path / "missing.pdf")
