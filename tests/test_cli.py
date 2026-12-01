"""Testes integrados para a CLI (main.py)."""

from __future__ import annotations

import gc
from pathlib import Path

import docx
import pymupdf
from libzim.writer import Creator, Hint, Item, StringProvider

import main as cli


class _CliZimItem(Item):
    def __init__(self, path: str, title: str, content: str) -> None:
        super().__init__()
        self._path = path
        self._title = title
        self._content = content

    def get_path(self) -> str:
        return self._path

    def get_title(self) -> str:
        return self._title

    def get_mimetype(self) -> str:
        return "text/html"

    def get_contentprovider(self) -> StringProvider:
        return StringProvider(self._content)

    def get_hints(self) -> dict:
        return {Hint.FRONT_ARTICLE: True}


def _create_sample_zim(dest: Path) -> Path:
    creator = Creator(dest)
    creator.config_indexing(True, "eng")
    with creator:
        creator.add_item(
            _CliZimItem(
                "A/Solar_System",
                "Solar System",
                "<html><body><h1>Solar System</h1><p>The Sun is at the center.</p></body></html>",
            )
        )
        creator.add_item(
            _CliZimItem(
                "A/Photosynthesis",
                "Photosynthesis",
                "<html><body><h1>Photosynthesis</h1><p>Photosynthesis is a biological process.</p></body></html>",
            )
        )
        creator.add_item(
            _CliZimItem(
                "A/Python",
                "Python",
                "<html><body><h1>Python</h1><p>Python is a programming language.</p></body></html>",
            )
        )
        creator.set_mainpath("A/Solar_System")
    return dest


class _FakeTranslator:
    """Substituto determinístico do Argos Translate para testes integrados da CLI."""

    def __init__(
        self,
        source_lang: str,
        target_lang: str,
        max_chunk_chars: int = 1200,
        auto_download: bool = True,
        status_callback=None,
    ) -> None:
        self.source_lang = source_lang
        self.target_lang = target_lang
        self.auto_download = auto_download
        self.status_callback = status_callback

    def ensure_language_package(self):
        return None

    def translate_document(self, doc, progress_callback=None):
        from readers import Document, TextBlock

        new_blocks = []
        total = len(doc.blocks)
        for idx, block in enumerate(doc.blocks, start=1):
            new_blocks.append(
                TextBlock(
                    kind=block.kind,
                    text=f"[{self.target_lang.upper()}] {block.text}",
                    level=block.level,
                )
            )
            if progress_callback is not None:
                progress_callback(idx, total)

        meta = dict(doc.metadata)
        meta.update({"failed_blocks": 0, "failed_chunks": 0})
        return Document(
            title=f"[{self.target_lang.upper()}] {doc.title}",
            blocks=new_blocks,
            source_path=doc.source_path,
            metadata=meta,
        )


def _create_short_pdf(path: Path) -> Path:
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Short PDF Title", fontsize=20)
    page.insert_text(
        (72, 115),
        "This is a short PDF paragraph for integration testing.",
        fontsize=11,
    )
    pdf.set_metadata({"title": ""})
    pdf.save(str(path))
    pdf.close()
    return path


def test_cli_txt_to_markdown(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "OfflineTranslator", _FakeTranslator)

    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("Hello world.\n\nSecond paragraph.", encoding="utf-8")
    out_dir = tmp_path / "out_txt"

    code = cli.main([str(txt_path), "-s", "en", "-t", "pt", "-o", str(out_dir), "-f", "md"])
    assert code == 0

    exported = out_dir / "[PT] notes.md"
    assert exported.exists()
    content = exported.read_text(encoding="utf-8")
    assert "# [PT] notes" in content
    assert "[PT] Hello world." in content
    assert "[PT] Second paragraph." in content


def test_cli_pdf_to_docx(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "OfflineTranslator", _FakeTranslator)

    pdf_path = _create_short_pdf(tmp_path / "short.pdf")
    out_dir = tmp_path / "out_pdf"

    code = cli.main([str(pdf_path), "-s", "en", "-t", "pt", "-o", str(out_dir), "-f", "docx"])
    assert code == 0

    files = list(out_dir.glob("*.docx"))
    assert len(files) == 1
    loaded = docx.Document(str(files[0]))
    full_text = "\n".join(p.text for p in loaded.paragraphs)
    assert "[PT] Short PDF Title" in full_text
    assert "short PDF paragraph" in full_text


def test_cli_zim_list_single_and_all(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "OfflineTranslator", _FakeTranslator)

    zim_path = _create_sample_zim(tmp_path / "mini.zim")

    # 1. Listagem
    code = cli.main([str(zim_path), "--list-articles", "--search", "Solar"])
    assert code == 0
    captured = capsys.readouterr()
    assert "Solar System" in captured.out
    assert "Photosynthesis" not in captured.out

    # 2. Tradução de um único artigo
    out_single = tmp_path / "out_single"
    code = cli.main(
        [str(zim_path), "--article", "Photosynthesis", "-o", str(out_single), "-f", "txt"]
    )
    assert code == 0
    single_file = out_single / "[PT] Photosynthesis.txt"
    assert single_file.exists()
    assert "[PT] Photosynthesis is a biological process" in single_file.read_text(
        encoding="utf-8"
    )

    # 3. Tradução de todos os artigos
    out_all = tmp_path / "out_all"
    code = cli.main([str(zim_path), "--all", "-o", str(out_all), "-f", "md"])
    assert code == 0
    exported_md = list(out_all.glob("*.md"))
    assert len(exported_md) == 3

    gc.collect()


def test_cli_error_handling(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "OfflineTranslator", _FakeTranslator)

    # Arquivo inexistente
    assert cli.main([str(tmp_path / "missing.txt")]) == 1

    # Artigo inexistente em ZIM
    zim_path = _create_sample_zim(tmp_path / "err.zim")
    assert cli.main([str(zim_path), "--article", "Unknown Article"]) == 1
    assert "não encontrado" in capsys.readouterr().err.lower()

    # ZIM sem especificar --list-articles / --article / --all
    assert cli.main([str(zim_path)]) == 2

    # Extensão não suportada
    bad_ext = tmp_path / "data.csv"
    bad_ext.write_text("a,b\n1,2\n", encoding="utf-8")
    assert cli.main([str(bad_ext)]) == 1

    gc.collect()
