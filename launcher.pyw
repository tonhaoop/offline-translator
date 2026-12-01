"""Lançador desktop sem console para o Tradutor Offline (Streamlit + pywebview)."""

from __future__ import annotations

import argparse
import atexit
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Sequence

HOST = "127.0.0.1"
DEFAULT_PORT = 8501
APP_TITLE = "Tradutor Offline"


def get_project_dir() -> Path:
    return Path(__file__).resolve().parent


def get_venv_python(project_dir: Path | None = None) -> Path:
    """Retorna o executável python.exe do ambiente virtual .venv do projeto."""
    root = project_dir or get_project_dir()
    candidate = root / ".venv" / "Scripts" / "python.exe"
    if candidate.exists():
        return candidate
    return Path(sys.executable)


def is_port_open(host: str = HOST, port: int = DEFAULT_PORT, timeout: float = 0.5) -> bool:
    """Verifica se uma porta TCP local já está aceitando conexões."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _is_streamlit_healthy(host: str = HOST, port: int = DEFAULT_PORT) -> bool:
    health_url = f"http://{host}:{port}/_stcore/health"
    try:
        with urllib.request.urlopen(health_url, timeout=1.0) as resp:
            return resp.status == 200
    except (urllib.error.URLError, OSError):
        return False


def wait_for_server(
    host: str = HOST,
    port: int = DEFAULT_PORT,
    timeout: float = 30.0,
    process: subprocess.Popen | None = None,
) -> bool:
    """Aguarda até que o servidor Streamlit esteja pronto na porta informada."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process is not None and process.poll() is not None:
            return False
        if is_port_open(host, port, timeout=0.4) and _is_streamlit_healthy(host, port):
            return True
        time.sleep(0.25)
    return is_port_open(host, port, timeout=0.5)


def start_streamlit(
    project_dir: Path | None = None,
    python_exe: Path | None = None,
    port: int = DEFAULT_PORT,
) -> subprocess.Popen:
    """Inicia o servidor Streamlit em segundo plano sem janela de console."""
    root = (project_dir or get_project_dir()).resolve()
    py_bin = python_exe or get_venv_python(root)
    app_file = root / "app.py"

    cmd = [
        str(py_bin),
        "-m",
        "streamlit",
        "run",
        str(app_file),
        "--server.headless",
        "true",
        "--server.address",
        HOST,
        "--server.port",
        str(port),
        "--browser.gatherUsageStats",
        "false",
    ]

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(
        cmd,
        cwd=str(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )


def stop_server(process: subprocess.Popen | None) -> None:
    """Encerra o processo Streamlit e quaisquer filhos sem deixar processos órfãos."""
    if process is None:
        return
    if process.poll() is not None:
        return

    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            check=False,
        )
        try:
            process.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            pass

    try:
        process.terminate()
        process.wait(timeout=5)
    except Exception:
        try:
            process.kill()
            process.wait(timeout=3)
        except Exception:
            pass


def _show_browser_fallback(url: str, started_by_us: bool, auto_close_seconds: float | None) -> None:
    webbrowser.open(url)
    if not started_by_us:
        return

    if auto_close_seconds is not None:
        time.sleep(max(auto_close_seconds, 0.1))
        return

    try:
        import tkinter as tk

        root = tk.Tk()
        root.title(APP_TITLE)
        root.geometry("420x150")
        root.resizable(False, False)

        label = tk.Label(
            root,
            text=(
                "O Tradutor Offline foi aberto no navegador padrão.\n\n"
                "Feche esta janela ou clique no botão abaixo para\n"
                "encerrar o servidor local com segurança."
            ),
            pady=16,
        )
        label.pack()

        btn = tk.Button(root, text="Encerrar Tradutor Offline", command=root.destroy, padx=12, pady=6)
        btn.pack()
        root.mainloop()
    except Exception:
        # Caso nem tkinter esteja disponível, aguarda brevemente antes de encerrar.
        time.sleep(1.0)


def open_ui(
    url: str,
    icon_path: Path | None = None,
    auto_close_seconds: float | None = None,
    started_by_us: bool = False,
) -> None:
    """Abre a interface em janela nativa pywebview ou no navegador como fallback."""
    try:
        import webview  # type: ignore

        window = webview.create_window(
            APP_TITLE,
            url=url,
            width=1140,
            height=780,
            min_size=(820, 600),
        )

        def _auto_closer(win) -> None:
            if auto_close_seconds is not None:
                time.sleep(max(auto_close_seconds, 0.1))
                try:
                    win.destroy()
                except Exception:
                    pass

        start_kwargs: dict[str, object] = {}
        if icon_path is not None and icon_path.exists():
            start_kwargs["icon"] = str(icon_path)

        if auto_close_seconds is not None and window is not None:
            webview.start(_auto_closer, window, **start_kwargs)
        else:
            webview.start(**start_kwargs)
    except Exception:
        _show_browser_fallback(url, started_by_us=started_by_us, auto_close_seconds=auto_close_seconds)


def _show_error_dialog(message: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP_TITLE, message)
        root.destroy()
    except Exception:
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lançador desktop do Tradutor Offline.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--auto-close",
        type=float,
        default=None,
        help="Fecha a janela automaticamente após N segundos (uso em testes).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    project_dir = get_project_dir()
    icon_path = project_dir / "app_icon.ico"
    url = f"http://{HOST}:{args.port}"

    process: subprocess.Popen | None = None
    started_by_us = False

    def _cleanup() -> None:
        if started_by_us:
            stop_server(process)

    atexit.register(_cleanup)

    try:
        if not is_port_open(HOST, args.port):
            python_exe = get_venv_python(project_dir)
            process = start_streamlit(project_dir=project_dir, python_exe=python_exe, port=args.port)
            started_by_us = True
            if not wait_for_server(HOST, args.port, timeout=30.0, process=process):
                stop_server(process)
                _show_error_dialog(
                    "Não foi possível iniciar o servidor local do Tradutor Offline."
                )
                return 1

        open_ui(
            url=url,
            icon_path=icon_path,
            auto_close_seconds=args.auto_close,
            started_by_us=started_by_us,
        )
        return 0
    finally:
        if started_by_us:
            stop_server(process)


if __name__ == "__main__":
    raise SystemExit(main())
