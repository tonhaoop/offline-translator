"""Interface web opcional com Streamlit para o tradutor 100% offline."""

from __future__ import annotations

import tempfile
from pathlib import Path

import streamlit as st

from exporter import export_document, get_default_output_dir
from readers import read_document
from readers.zim_reader import ZimReader
from translator import OfflineTranslator


def _save_uploaded_file(uploaded_file) -> Path:
    suffix = Path(uploaded_file.name).suffix
    temp_dir = Path(tempfile.mkdtemp(prefix="offline_translator_"))
    dest = temp_dir / f"input{suffix}"
    dest.write_bytes(uploaded_file.getvalue())
    return dest


def main() -> None:
    st.set_page_config(page_title="Tradutor Offline (ZIM / PDF / TXT)", layout="centered")
    st.title("Tradutor 100% Offline")
    st.caption(
        "Traduza artigos da Wikipedia (.zim), PDFs e textos (.txt / .md) usando Argos Translate."
    )

    with st.sidebar:
        st.header("Configurações")
        source_lang = st.text_input("Idioma de origem", value="en").strip().lower()
        target_lang = st.text_input("Idioma de destino", value="pt").strip().lower()
        export_fmt = st.selectbox("Formato de saída", options=["md", "txt", "docx"], index=0)
        output_dir = Path(
            st.text_input("Pasta de saída", value=str(get_default_output_dir()))
        )
        ocr_lang = st.text_input("Idioma OCR (Tesseract)", value="eng").strip()
        offline_only = st.checkbox(
            "Modo offline estrito (não baixar modelos)", value=False
        )

    input_mode = st.radio(
        "Origem do arquivo",
        options=["Caminho local (recomendado para ZIM grande)", "Enviar arquivo"],
        horizontal=True,
    )

    active_path: Path | None = None
    if input_mode == "Enviar arquivo":
        uploaded = st.file_uploader(
            "Selecione um arquivo (.zim, .pdf, .txt, .md)",
            type=["zim", "pdf", "txt", "md", "markdown"],
        )
        if uploaded is not None:
            active_path = _save_uploaded_file(uploaded)
    else:
        raw_path = st.text_input(
            "Caminho completo do arquivo",
            placeholder="Ex.: tests/fixtures/sample.zim",
        ).strip()
        if raw_path:
            active_path = Path(raw_path)

    if active_path is None:
        st.info("Informe um arquivo de entrada para começar.")
        return

    if not active_path.exists():
        st.error(f"Arquivo não encontrado: {active_path}")
        return

    ext = active_path.suffix.lower()
    translator = OfflineTranslator(
        source_lang=source_lang,
        target_lang=target_lang,
        auto_download=not offline_only,
        status_callback=st.warning,
    )

    if ext == ".zim":
        try:
            with ZimReader(active_path) as reader:
                search_query = st.text_input("Filtrar artigos ZIM por título", value="")
                titles = reader.list_articles(query=search_query or None, limit=200)
                st.write(f"Artigos encontrados (máx. 200 exibidos): **{len(titles)}**")

                zim_mode = st.radio(
                    "Modo de tradução ZIM",
                    options=["Artigo específico", "Vários artigos (lote)"],
                    horizontal=True,
                )

                if zim_mode == "Artigo específico":
                    selected_title = st.selectbox("Selecione o artigo", options=titles)
                    if st.button("Traduzir artigo", type="primary") and selected_title:
                        with st.spinner("Preparando modelo e traduzindo..."):
                            translator.ensure_language_package()
                            doc = reader.find_article(selected_title)
                            progress_bar = st.progress(0.0)
                            total = max(len(doc.blocks), 1)
                            translated = translator.translate_document(
                                doc,
                                progress_callback=lambda done, tot: progress_bar.progress(
                                    done / max(tot, 1)
                                ),
                            )
                            out_path = export_document(translated, output_dir, fmt=export_fmt)
                        st.success(f"Arquivo salvo em: {out_path}")
                else:
                    max_batch = st.number_input(
                        "Limite de artigos (0 = todos os listados)",
                        min_value=0,
                        value=10,
                        step=1,
                    )
                    if st.button("Traduzir lote", type="primary"):
                        translator.ensure_language_package()
                        limit_val = int(max_batch) if max_batch > 0 else None
                        target_titles = reader.list_articles(
                            query=search_query or None, limit=limit_val
                        )
                        progress_bar = st.progress(0.0)
                        exported: list[Path] = []
                        total_articles = max(len(target_titles), 1)

                        for idx, doc in enumerate(
                            reader.iter_articles(
                                limit=limit_val, query=search_query or None
                            ),
                            start=1,
                        ):
                            try:
                                translated = translator.translate_document(doc)
                                exported.append(
                                    export_document(translated, output_dir, fmt=export_fmt)
                                )
                            except Exception as exc:
                                st.warning(f"Falha ao traduzir '{doc.title}': {exc}")
                            progress_bar.progress(idx / total_articles)

                        st.success(
                            f"{len(exported)} artigo(s) exportado(s) para '{output_dir}'."
                        )
        except Exception as exc:
            st.error(f"Erro ao processar arquivo ZIM: {exc}")
        return

    if st.button("Traduzir arquivo", type="primary"):
        try:
            with st.spinner("Lendo arquivo e preparando modelo..."):
                doc = read_document(active_path, ocr_lang=ocr_lang)
                if doc.metadata.get("ocr_needed"):
                    st.warning(
                        "Este PDF parece escaneado e o Tesseract OCR não foi encontrado no PATH."
                    )
                translator.ensure_language_package()

            progress_bar = st.progress(0.0)
            translated = translator.translate_document(
                doc,
                progress_callback=lambda done, tot: progress_bar.progress(
                    done / max(tot, 1)
                ),
            )
            out_path = export_document(translated, output_dir, fmt=export_fmt)
            failed = translated.metadata.get("failed_blocks", 0)
            if failed:
                st.warning(
                    f"{failed} bloco(s) falharam e mantiveram o texto original."
                )
            st.success(f"Arquivo traduzido salvo em: {out_path}")
        except Exception as exc:
            st.error(f"Erro durante a tradução: {exc}")


if __name__ == "__main__":
    main()
