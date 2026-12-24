"""Instalación de la app nativa flotante (Jarvis.app): escribe ~/.jarvis/app.json, compila y copia a ~/Applications."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from ..config import jarvis_home, load_config

PROJECT = Path(__file__).resolve().parents[2]
MACAPP = PROJECT / "macapp"


def run_app(action: str, open_after: bool = False) -> int:
    cfg = load_config()
    home = jarvis_home()
    if action in ("install", "build"):
        launch = {"python": sys.executable, "home": str(home), "port": cfg.ui.port}
        fixed = Path("~/.jarvis").expanduser()  # la app siempre lee ~/.jarvis/app.json; dentro va el JARVIS_HOME real
        fixed.mkdir(parents=True, exist_ok=True)
        (fixed / "app.json").write_text(json.dumps(launch, indent=1), encoding="utf-8")
        print(f"app.json escrito en {fixed / 'app.json'} (python={sys.executable}, home={home})", flush=True)
        r = subprocess.run(["/bin/zsh", str(MACAPP / "build.sh")], capture_output=True, text=True)
        print(r.stdout.strip() or r.stderr.strip(), flush=True)
        if r.returncode != 0:
            return 1
        built = MACAPP / "dist" / "Jarvis.app"
        if action == "install":
            dest = Path("~/Applications").expanduser() / "Jarvis.app"
            dest.parent.mkdir(exist_ok=True)
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(built, dest, symlinks=True)
            print(f"instalada en {dest}. Primer arranque: macOS pedirá permiso de micrófono a Jarvis.app.", flush=True)
            if open_after:
                subprocess.run(["open", str(dest)])
        return 0
    if action == "open":
        dest = Path("~/Applications").expanduser() / "Jarvis.app"
        if not dest.exists():
            print("no está instalada: jarvis app install", flush=True)
            return 1
        subprocess.run(["open", str(dest)])
        return 0
    if action == "uninstall":
        dest = Path("~/Applications").expanduser() / "Jarvis.app"
        subprocess.run(["pkill", "-x", "Jarvis"], capture_output=True)
        if dest.exists():
            shutil.rmtree(dest)
        (Path("~/.jarvis").expanduser() / "app.json").unlink(missing_ok=True)
        print("app eliminada (la memoria en ~/.jarvis no se toca)", flush=True)
        return 0
    return 1
