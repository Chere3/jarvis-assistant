"""LaunchAgent opcional de macOS. Solo se instala/desinstala de forma explícita."""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from ..config import jarvis_home, load_config

LABEL = "com.jarvis-assistant.serve"


def plist_path() -> Path:
    return Path("~/Library/LaunchAgents").expanduser() / f"{LABEL}.plist"


def run_launchagent(action: str) -> int:
    cfg = load_config()
    p = plist_path()
    uid = os.getuid()
    if action == "status":
        r = subprocess.run(["launchctl", "print", f"gui/{uid}/{LABEL}"], capture_output=True, text=True)
        print(f"plist: {p} ({'existe' if p.exists() else 'no instalado'})")
        print("launchd:", "cargado" if r.returncode == 0 else "no cargado")
        return 0
    if action == "install":
        logs = cfg.logging.dir
        logs.mkdir(parents=True, exist_ok=True)
        plist = {
            "Label": LABEL,
            "ProgramArguments": [sys.executable, "-m", "jarvis.cli", "serve", "--listen"],
            "WorkingDirectory": str(jarvis_home()),
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "ThrottleInterval": 10,
            "StandardOutPath": str(logs / "launchagent.out.log"),
            "StandardErrorPath": str(logs / "launchagent.err.log"),
            "EnvironmentVariables": {"JARVIS_HOME": str(jarvis_home()), "PATH": os.environ.get("PATH", "/usr/bin:/bin")},
        }
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "wb") as f:
            plistlib.dump(plist, f)
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(p)], capture_output=True, text=True)
        print(f"instalado en {p}; launchctl bootstrap → {'ok' if r.returncode == 0 else r.stderr.strip()}")
        print("Nota: el proceso evita duplicados con un archivo de bloqueo; los logs de la app rotan (2 MB x 5). "
              "Los logs de launchd (stdout/err) no rotan: vacíalos si crecen.")
        return 0 if r.returncode == 0 else 1
    if action == "uninstall":
        r = subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True, text=True)
        if p.exists():
            p.unlink()
        print(f"desinstalado ({'descargado de launchd' if r.returncode == 0 else 'no estaba cargado'}); plist eliminado")
        return 0
    return 1
