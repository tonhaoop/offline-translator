"""Testes unitários para exporter.py."""

from __future__ import annotations

import docx
import pytest

from exporter import export_document, sanitize_filename
from readers import Document, TextBlock


def _sample_doc() -> Document:
    return Document(
        title="Sistema Solar",
        blocks=[
            TextBlock(kind="heading", text="Sistema Solar", level=1),
            TextBlock(
                kind="paragraph",
                text="O Sistema Solar é composto pelo Sol e planetas.",
                level=0,
            ),
            TextBlock(kind="heading", text="Planetas internos", level=2),
            TextBlock(kind="paragraph", text="Mercúrio, Vênus, Terra e Marte.", level=0),
        ],
    )


def test_sanitize_filename():
    assert sanitize_filename('Python: <Guide> / "v1"?*') == "Python_ _Guide_ _ _v1___"
    assert sanitize_filename("   ...   ") == "untitled"
    assert sanitize_filename("CON") == "_CON"
    assert len(sanitize_filename("A" * 200, max_length=50)) == 50


def test_export_markdown_avoids_duplicate_h1(tmp_path):
    out_path = export_document(_sample_doc(), tmp_path, fmt="md")
    assert out_path.name == "Sistema Solar.md"
    text = out_path.read_text(encoding="utf-8")

    assert text.count("# Sistema Solar") == 1
    assert "## Planetas internos" in text
    assert "Mercúrio, Vênus, Terra e Marte." in text


def test_export_txt(tmp_path):
    out_path = export_document(_sample_doc(), tmp_path, fmt="txt")
    assert out_path.name == "Sistema Solar.txt"
    text = out_path.read_text(encoding="utf-8")

    assert text.startswith("Sistema Solar\n=============")
    assert "Planetas internos" in text
    assert "O Sistema Solar é composto pelo Sol e planetas." in text


def test_export_docx(tmp_path):
    out_path = export_document(_sample_doc(), tmp_path, fmt="docx")
    assert out_path.name == "Sistema Solar.docx"
    assert out_path.exists()

    loaded = docx.Document(str(out_path))
    texts = [p.text for p in loaded.paragraphs if p.text.strip()]
    assert texts == [
        "Sistema Solar",
        "O Sistema Solar é composto pelo Sol e planetas.",
        "Planetas internos",
        "Mercúrio, Vênus, Terra e Marte.",
    ]
    assert loaded.paragraphs[0].style.name == "Title"
    assert loaded.paragraphs[2].style.name == "Heading 2"


def test_export_invalid_format_raises(tmp_path):
    with pytest.raises(ValueError, match="Formato de exportação inválido"):
        export_document(_sample_doc(), tmp_path, fmt="html")
