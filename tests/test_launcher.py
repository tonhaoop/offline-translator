"""Testes unitários para launcher.pyw e criar_atalho.py."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import socket
import subprocess
import sys
from pathlib import Path

from PIL import Image

from criar_atalho import generate_icon


def _load_launcher():
    launcher_path = Path(__file__).resolve().parent.parent / "launcher.pyw"
    loader = importlib.machinery.SourceFileLoader("launcher_mod", str(launcher_path))
    spec = importlib.util.spec_from_loader("launcher_mod", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_generate_icon_creates_valid_ico(tmp_path):
    icon_file = generate_icon(tmp_path / "app_icon.ico")
    assert icon_file.exists()
    with Image.open(icon_file) as img:
        assert img.format == "ICO"
        assert img.size[0] >= 16


def test_is_port_open_detects_bound_and_unbound_ports():
    launcher = _load_launcher()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.listen(1)
        assert launcher.is_port_open("127.0.0.1", port) is True

    assert launcher.is_port_open("127.0.0.1", port) is False


def test_launcher_reuses_existing_server_without_spawning_or_killing(monkeypatch):
    launcher = _load_launcher()
    called = {"started": False, "stopped": False, "opened_url": None}

    monkeypatch.setattr(launcher, "is_port_open", lambda host, port: True)
    monkeypatch.setattr(
        launcher,
        "start_streamlit",
        lambda **kwargs: called.__setitem__("started", True),
    )
    monkeypatch.setattr(
        launcher,
        "stop_server",
        lambda proc: called.__setitem__("stopped", True),
    )
    monkeypatch.setattr(
        launcher,
        "open_ui",
        lambda url, icon_path=None, auto_close_seconds=None, started_by_us=False: called.__setitem__(
            "opened_url", (url, started_by_us)
        ),
    )

    code = launcher.main(["--port", "8599"])
    assert code == 0
    assert called["started"] is False
    assert called["stopped"] is False
    assert called["opened_url"] == ("http://127.0.0.1:8599", False)


def test_stop_server_terminates_running_process():
    launcher = _load_launcher()
    proc = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert proc.poll() is None
    launcher.stop_server(proc)
    assert proc.poll() is not None
