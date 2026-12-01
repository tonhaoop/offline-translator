"""Gera o ícone do aplicativo (.ico) e cria o atalho na Área de Trabalho do Windows."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

APP_NAME = "Tradutor Offline"


def get_project_dir() -> Path:
    return Path(__file__).resolve().parent


def get_desktop_dir() -> Path:
    """Resolve o caminho real da Área de Trabalho do usuário no Windows."""
    if os.name == "nt":
        try:
            buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
            # CSIDL_DESKTOPDIRECTORY (16)
            if (
                ctypes.windll.shell32.SHGetFolderPathW(None, 16, None, 0, buf) == 0
                and buf.value
            ):
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Desktop"


def generate_icon(icon_path: Path) -> Path:
    """Gera um ícone multi-resolução (.ico) limpo usando Pillow."""
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fundo em quadrado arredondado azul-petróleo
    draw.rounded_rectangle(
        (12, 12, size - 12, size - 12),
        radius=48,
        fill=(18, 86, 136, 255),
        outline=(110, 195, 235, 255),
        width=6,
    )

    # Faixa superior sutil
    draw.rounded_rectangle(
        (26, 26, size - 26, 92),
        radius=28,
        fill=(26, 115, 175, 255),
    )

    # Letra "T" estilizada (Tradutor) desenhada geometricamente para não depender de fontes
    white = (255, 255, 255, 255)
    draw.rounded_rectangle((68, 62, 188, 90), radius=10, fill=white)
    draw.rounded_rectangle((114, 62, 142, 186), radius=10, fill=white)

    # Setas bidirecionais de tradução na base
    accent = (120, 230, 210, 255)
    # Seta para a direita
    draw.rounded_rectangle((64, 198, 174, 212), radius=6, fill=accent)
    draw.polygon([(170, 188), (198, 205), (170, 222)], fill=accent)

    icon_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(
        icon_path,
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    return icon_path


def _ps_escape(value: str) -> str:
    return value.replace("'", "''")


def create_desktop_shortcut(
    project_dir: Path | None = None,
    desktop_dir: Path | None = None,
) -> Path:
    """Cria o atalho 'Tradutor Offline.lnk' na Área de Trabalho apontando para pythonw.exe."""
    root = (project_dir or get_project_dir()).resolve()
    desktop = (desktop_dir or get_desktop_dir()).resolve()
    desktop.mkdir(parents=True, exist_ok=True)

    icon_path = generate_icon(root / "app_icon.ico")
    launcher_path = root / "launcher.pyw"
    pythonw_path = root / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw_path.exists():
        pythonw_path = Path(sys.executable)

    shortcut_path = desktop / f"{APP_NAME}.lnk"

    if os.name != "nt":
        raise RuntimeError("A criação de atalho .lnk é suportada apenas no Windows.")

    ps_script = (
        "$WshShell = New-Object -ComObject WScript.Shell\n"
        f"$Shortcut = $WshShell.CreateShortcut('{_ps_escape(str(shortcut_path))}')\n"
        f"$Shortcut.TargetPath = '{_ps_escape(str(pythonw_path))}'\n"
        f"$Shortcut.Arguments = '\"{_ps_escape(str(launcher_path))}\"'\n"
        f"$Shortcut.WorkingDirectory = '{_ps_escape(str(root))}'\n"
        f"$Shortcut.IconLocation = '{_ps_escape(str(icon_path))},0'\n"
        "$Shortcut.Description = 'Tradutor 100% Offline (ZIM, PDF, TXT e Markdown)'\n"
        "$Shortcut.Save()\n"
    )
    encoded = base64.b64encode(ps_script.encode("utf-16-le")).decode("ascii")

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Falha ao criar atalho do Windows: {result.stderr.strip() or result.stdout.strip()}"
        )

    return shortcut_path


def main() -> int:
    shortcut_path = create_desktop_shortcut()
    print(f"Ícone gerado em: {get_project_dir() / 'app_icon.ico'}")
    print(f"Atalho criado na Área de Trabalho: {shortcut_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
