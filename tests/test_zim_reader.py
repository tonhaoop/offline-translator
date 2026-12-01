"""Testes unitários para readers/zim_reader.py."""

from __future__ import annotations

import gc
from pathlib import Path

import pytest
from libzim.writer import Creator, Hint, Item, StringProvider

from readers import ArticleNotFoundError, CorruptedFileError
from readers.zim_reader import ZimReader, html_to_document


class _SampleZimItem(Item):
    def __init__(self, path: str, title: str, mimetype: str, content: str) -> None:
        super().__init__()
        self._path = path
        self._title = title
        self._mimetype = mimetype
        self._content = content

    def get_path(self) -> str:
        return self._path

    def get_title(self) -> str:
        return self._title

    def get_mimetype(self) -> str:
        return self._mimetype

    def get_contentprovider(self) -> StringProvider:
        return StringProvider(self._content)

    def get_hints(self) -> dict:
        return {Hint.FRONT_ARTICLE: self._mimetype == "text/html"}


def create_sample_zim(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    creator = Creator(dest)
    creator.config_indexing(True, "eng")
    with creator:
        creator.add_item(
            _SampleZimItem(
                "A/Solar_System",
                "Solar System",
                "text/html",
                """
                <html>
                  <head><title>Solar System - Wikipedia</title></head>
                  <body>
                    <nav>Navigation Menu</nav>
                    <div class="infobox">Infobox Noise</div>
                    <script>console.log("ignore me");</script>
                    <style>.x { color: red; }</style>
                    <h1>Solar System</h1>
                    <p>The Solar System is the gravitationally bound system of the Sun.<sup class="reference">[1]</sup></p>
                    <h2>Inner planets<span class="mw-editsection">[edit]</span></h2>
                    <p>The four inner planets are Mercury, Venus, Earth, and Mars.</p>
                    <div class="navbox">Navbox Footer Links</div>
                    <div class="reflist"><ol><li>Ref 1</li></ol></div>
                    <footer>Wikipedia Footer</footer>
                  </body>
                </html>
                """,
            )
        )
        creator.add_item(
            _SampleZimItem(
                "A/Photosynthesis",
                "Photosynthesis",
                "text/html",
                """
                <html>
                  <body>
                    <h1>Photosynthesis</h1>
                    <p>Photosynthesis is a biological process used by plants to convert light energy.</p>
                    <h2>Stages</h2>
                    <p>It includes light-dependent reactions and the Calvin cycle.</p>
                  </body>
                </html>
                """,
            )
        )
        creator.add_item(
            _SampleZimItem(
                "A/Python_Language",
                "Python (programming language)",
                "text/html",
                """
                <html>
                  <body>
                    <h1>Python (programming language)</h1>
                    <p>Python is a high-level, general-purpose programming language.</p>
                  </body>
                </html>
                """,
            )
        )
        creator.add_item(
            _SampleZimItem("assets/style.css", "", "text/css", "body { margin: 0; }")
        )
        creator.add_redirection("A/Sun_System", "Sun System", "A/Solar_System", {})
        creator.set_mainpath("A/Solar_System")
    return dest


@pytest.fixture
def sample_zim_path(tmp_path) -> Path:
    return create_sample_zim(tmp_path / "sample_wiki.zim")


def test_html_to_document_cleans_noise_and_preserves_structure():
    html = """
    <html><body>
      <script>alert(1)</script>
      <div class="infobox">Infobox data</div>
      <h1>Article Heading</h1>
      <p>First <b>clean</b> sentence.<sup class="reference">[2]</sup></p>
      <h2>Section A<span class="mw-editsection">[edit]</span></h2>
      <p>Second paragraph.</p>
      <div class="navbox">Related links</div>
    </body></html>
    """
    doc = html_to_document(html, fallback_title="Fallback")
    assert doc.title == "Article Heading"
    assert [(b.kind, b.level, b.text) for b in doc.blocks] == [
        ("heading", 1, "Article Heading"),
        ("paragraph", 0, "First clean sentence."),
        ("heading", 2, "Section A"),
        ("paragraph", 0, "Second paragraph."),
    ]


def test_zim_list_and_search_articles(sample_zim_path):
    with ZimReader(sample_zim_path) as reader:
        all_titles = reader.list_articles()
        assert set(all_titles) == {
            "Solar System",
            "Photosynthesis",
            "Python (programming language)",
        }

        filtered = reader.list_articles(query="photo")
        assert filtered == ["Photosynthesis"]

        limited = reader.list_articles(limit=2)
        assert len(limited) == 2

    gc.collect()


def test_zim_find_article_exact_and_case_insensitive(sample_zim_path):
    with ZimReader(sample_zim_path) as reader:
        doc_exact = reader.find_article("Solar System")
        assert doc_exact.title == "Solar System"
        texts = [b.text for b in doc_exact.blocks]
        assert "The Solar System is the gravitationally bound system of the Sun." in texts
        assert "Inner planets" in texts
        assert all("Infobox Noise" not in t and "Navbox Footer" not in t for t in texts)

        doc_ci = reader.find_article("solar system")
        assert doc_ci.title == "Solar System"

        with pytest.raises(ArticleNotFoundError):
            reader.find_article("Nonexistent Article")

    gc.collect()


def test_zim_iter_articles(sample_zim_path):
    with ZimReader(sample_zim_path) as reader:
        docs = list(reader.iter_articles())
        assert len(docs) == 3
        assert {d.title for d in docs} == {
            "Solar System",
            "Photosynthesis",
            "Python (programming language)",
        }

        limited_docs = list(reader.iter_articles(limit=1))
        assert len(limited_docs) == 1

    gc.collect()


def test_zim_corrupted_and_missing(tmp_path):
    bad = tmp_path / "broken.zim"
    bad.write_bytes(b"corrupted zim bytes")
    with pytest.raises(CorruptedFileError):
        ZimReader(bad)

    with pytest.raises(FileNotFoundError):
        ZimReader(tmp_path / "missing.zim")
