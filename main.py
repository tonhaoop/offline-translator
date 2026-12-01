"""Interface de linha de comando (CLI) do tradutor 100% offline."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Sequence

from tqdm import tqdm

from exporter import SUPPORTED_EXPORT_FORMATS, export_document, get_default_output_dir
from readers import (
    ArticleNotFoundError,
    CorruptedFileError,
    Document,
    MissingDependencyError,
    ReaderError,
    SUPPORTED_EXTENSIONS,
    TranslationError,
    read_document,
)
from readers.zim_reader import ZimReader
from translator import OfflineTranslator

logger = logging.getLogger("offline_translator")


def _configure_logging(log_file: str | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))

    logging.basicConfig(
        level=logging.WARNING,
        format="%(levelname)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="offline-translator",
        description=(
            "Tradutor 100% offline (após download inicial do modelo) para arquivos "
            "ZIM (Kiwix/Wikipedia), PDF, TXT e Markdown."
        ),
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="Arquivo de entrada (.zim, .pdf, .txt, .md).",
    )
    parser.add_argument(
        "-s",
        "--source",
        default="en",
        help="Código do idioma de origem (padrão: en).",
    )
    parser.add_argument(
        "-t",
        "--target",
        default="pt",
        help="Código do idioma de destino (padrão: pt).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=str(get_default_output_dir()),
        help="Pasta de saída para os arquivos traduzidos (padrão: Documentos/Traducoes Offline).",
    )
    parser.add_argument(
        "-f",
        "--format",
        default="md",
        choices=sorted(SUPPORTED_EXPORT_FORMATS),
        help="Formato de exportação: txt, md ou docx (padrão: md).",
    )
    parser.add_argument(
        "--article",
        help="(Apenas ZIM) Título exato ou aproximado do artigo a traduzir.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="(Apenas ZIM) Traduz todos os artigos do arquivo ZIM.",
    )
    parser.add_argument(
        "--list-articles",
        action="store_true",
        help="(Apenas ZIM) Lista os títulos de artigos disponíveis e encerra.",
    )
    parser.add_argument(
        "--search",
        help="(Apenas ZIM) Filtra artigos por texto no título.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="(Apenas ZIM) Quantidade máxima de artigos a listar ou traduzir.",
    )
    parser.add_argument(
        "--ocr-lang",
        default="eng",
        help="Idioma usado pelo Tesseract OCR em PDFs escaneados (padrão: eng).",
    )
    parser.add_argument(
        "--max-chunk-chars",
        type=int,
        default=1200,
        help="Tamanho máximo por bloco enviado ao modelo (padrão: 1200).",
    )
    parser.add_argument(
        "--download-only",
        action="store_true",
        help="Baixa/instala o pacote do par de idiomas (requer internet) e encerra.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Modo offline estrito: falha se o modelo de idioma ainda não estiver instalado.",
    )
    parser.add_argument(
        "--log-file",
        help="Salva avisos e erros detalhados em um arquivo de log.",
    )
    return parser


def _translate_single_document(
    doc: Document,
    translator: OfflineTranslator,
    output_dir: Path,
    fmt: str,
    show_progress: bool = True,
) -> Path:
    total_blocks = len(doc.blocks)
    if doc.metadata.get("ocr_needed"):
        print(
            f"[AVISO] O PDF '{doc.title}' parece escaneado e o Tesseract OCR não está disponível; "
            "nenhum texto foi extraído."
        )

    with tqdm(
        total=total_blocks,
        desc=f"Traduzindo: {doc.title[:35]}",
        unit="bloco",
        disable=not show_progress or total_blocks == 0,
    ) as pbar:
        last_done = 0

        def on_progress(done: int, _total: int) -> None:
            nonlocal last_done
            delta = done - last_done
            if delta > 0:
                pbar.update(delta)
                last_done = done

        translated = translator.translate_document(doc, progress_callback=on_progress)

    failed = translated.metadata.get("failed_blocks", 0)
    if failed:
        print(
            f"[AVISO] '{doc.title}': {failed} bloco(s) falharam na tradução e "
            "mantiveram o texto original."
        )

    return export_document(translated, output_dir, fmt=fmt)


def _handle_zim(args: argparse.Namespace, input_path: Path) -> int:
    with ZimReader(input_path) as reader:
        if args.list_articles:
            titles = reader.list_articles(query=args.search, limit=args.limit)
            if not titles:
                print("Nenhum artigo encontrado no arquivo ZIM com o filtro informado.")
            else:
                for title in titles:
                    print(title)
                print(f"\nTotal exibido: {len(titles)} artigo(s).")
            return 0

        if not args.article and not args.all:
            print(
                "Erro: para arquivos .zim, informe --list-articles, --article \"Título\" ou --all.",
                file=sys.stderr,
            )
            return 2

        translator = OfflineTranslator(
            source_lang=args.source,
            target_lang=args.target,
            max_chunk_chars=args.max_chunk_chars,
            auto_download=not args.offline,
            status_callback=lambda msg: print(msg, file=sys.stderr),
        )
        translator.ensure_language_package()

        output_dir = Path(args.output)

        if args.article:
            doc = reader.find_article(args.article)
            out_path = _translate_single_document(
                doc, translator, output_dir=output_dir, fmt=args.format
            )
            print(f"Artigo traduzido salvo em: {out_path}")
            return 0

        matching_titles = reader.list_articles(query=args.search, limit=args.limit)
        if not matching_titles:
            print("Nenhum artigo correspondente encontrado para tradução.")
            return 0

        exported_count = 0
        failed_articles = 0
        seen_paths: set[Path] = set()

        with tqdm(
            total=len(matching_titles),
            desc="Artigos ZIM",
            unit="artigo",
        ) as pbar:
            for doc in reader.iter_articles(limit=args.limit, query=args.search):
                try:
                    translated = translator.translate_document(doc)
                    candidate_name = export_document(
                        translated,
                        output_dir=output_dir,
                        fmt=args.format,
                        overwrite=(output_dir / f"{translated.title}.{args.format}")
                        not in seen_paths,
                    )
                    if candidate_name in seen_paths:
                        candidate_name = export_document(
                            translated,
                            output_dir=output_dir,
                            fmt=args.format,
                            overwrite=False,
                        )
                    seen_paths.add(candidate_name)
                    exported_count += 1
                    failed_blocks = translated.metadata.get("failed_blocks", 0)
                    if failed_blocks:
                        logger.warning(
                            "Artigo '%s': %d bloco(s) mantidos no original.",
                            doc.title,
                            failed_blocks,
                        )
                except Exception as exc:
                    failed_articles += 1
                    logger.error("Falha ao processar artigo '%s': %s", doc.title, exc)
                finally:
                    pbar.update(1)

        print(
            f"Concluído: {exported_count} artigo(s) exportado(s) para '{output_dir}'. "
            f"Falhas em artigos: {failed_articles}."
        )
        return 0 if exported_count > 0 or failed_articles == 0 else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.log_file)

    try:
        if args.download_only:
            translator = OfflineTranslator(
                source_lang=args.source,
                target_lang=args.target,
                max_chunk_chars=args.max_chunk_chars,
                auto_download=True,
                status_callback=lambda msg: print(msg, file=sys.stderr),
            )
            translator.ensure_language_package()
            print(
                f"Pacote de idioma '{args.source} -> {args.target}' pronto para uso 100% offline."
            )
            return 0

        if not args.input:
            parser.print_help(sys.stderr)
            print(
                "\nErro: informe o arquivo de entrada ou use --download-only.",
                file=sys.stderr,
            )
            return 2

        input_path = Path(args.input)
        if not input_path.exists():
            raise FileNotFoundError(f"Arquivo de entrada não encontrado: {input_path}")

        ext = input_path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise ReaderError(
                f"Extensão '{ext}' não suportada. Use: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
            )

        if ext == ".zim":
            return _handle_zim(args, input_path)

        if args.list_articles:
            print(
                "Erro: --list-articles só pode ser usado com arquivos .zim.",
                file=sys.stderr,
            )
            return 2

        if args.article:
            logger.warning("O parâmetro --article é ignorado para arquivos %s.", ext)

        doc = read_document(input_path, ocr_lang=args.ocr_lang)
        translator = OfflineTranslator(
            source_lang=args.source,
            target_lang=args.target,
            max_chunk_chars=args.max_chunk_chars,
            auto_download=not args.offline,
            status_callback=lambda msg: print(msg, file=sys.stderr),
        )
        translator.ensure_language_package()

        out_path = _translate_single_document(
            doc,
            translator,
            output_dir=Path(args.output),
            fmt=args.format,
        )
        print(f"Arquivo traduzido salvo em: {out_path}")
        return 0

    except (
        FileNotFoundError,
        CorruptedFileError,
        ArticleNotFoundError,
        MissingDependencyError,
        TranslationError,
        ReaderError,
        ValueError,
    ) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        logger.error("%s", exc)
        return 1
    except KeyboardInterrupt:
        print("\nOperação interrompida pelo usuário.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Erro inesperado: {exc}", file=sys.stderr)
        logger.exception("Erro inesperado durante a execução")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
