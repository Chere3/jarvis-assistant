"""Diagnóstico: dependencias, configuración, dispositivos y conectividad, sin exponer secretos."""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from ..config import config_path, load_config


def _ok(label: str, ok: bool, detail: str = "") -> bool:
    print(f"  [{'OK' if ok else 'FALLO'}] {label}" + (f" — {detail}" if detail else ""), flush=True)
    return ok


def _info(label: str, detail: str) -> None:
    print(f"  [info] {label} — {detail}", flush=True)


def run_doctor(live: bool = False) -> bool:
    all_ok = True
    print("Sistema")
    all_ok &= _ok("macOS", sys.platform == "darwin", f"{platform.mac_ver()[0]} {platform.machine()}")
    all_ok &= _ok("Python", sys.version_info[:2] == (3, 12), sys.version.split()[0])

    print("Dependencias")
    for mod in ["claude_agent_sdk", "pydantic", "yaml", "sounddevice", "numpy", "faster_whisper", "openwakeword",
                "webrtcvad", "pvporcupine", "fastapi", "uvicorn", "pypdf"]:
        try:
            m = importlib.import_module(mod)
            _ok(mod, True, getattr(m, "__version__", ""))
        except Exception as e:
            all_ok &= _ok(mod, False, str(e))
    _info("ffmpeg (opcional, fixtures)", shutil.which("ffmpeg") or "no encontrado")

    print("Claude")
    claude_bin = shutil.which("claude")
    _info("Claude Code CLI en PATH", claude_bin or "no encontrado (el SDK usa su CLI empaquetado)")
    try:
        out = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True, timeout=15).stdout
        st = json.loads(out)
        all_ok &= _ok("autenticación del CLI", bool(st.get("loggedIn")),
                      f"método={st.get('authMethod')} plan={st.get('subscriptionType')} proveedor={st.get('apiProvider')}")
    except Exception as e:
        _info("autenticación del CLI", f"no comprobable ({type(e).__name__})")
    _info("modo de acceso", "solo sesión de Claude Code (claude.ai); la API directa no se usa")
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        _info("ANTHROPIC_API_KEY/AUTH_TOKEN", "presente en el entorno pero se IGNORA: el asistente no llama a la API")

    print("Configuración")
    try:
        cfg = load_config()
        _ok("archivo de configuración", True, f"{config_path()} ({'existe' if config_path().exists() else 'valores por defecto'})")
        _info("asistente", f"nombre={cfg.assistant.display_name!r} idioma={cfg.assistant.language} tz={cfg.assistant.timezone}")
        _info("modelo Claude", cfg.claude.model or "por defecto del CLI (valida con --live)")
        for label, p in [("memoria", cfg.memory.dir), ("runtime", cfg.memory.runtime_dir), ("workspace", cfg.tools.workspace_dir)]:
            p.mkdir(parents=True, exist_ok=True)
            all_ok &= _ok(f"directorio {label} escribible", os.access(p, os.W_OK), str(p))
        from ..memory.store import MemoryService
        svc = MemoryService(cfg.memory.dir, cfg.memory.runtime_dir, cfg.assistant.timezone)
        st = svc.stats()
        _info("memoria", f"{st['current']} recuerdos vigentes de {st['total']}, {st['sources']} fuentes, índice {st['indexed']} páginas, versión {st['version']}")
        stale = svc.index.stale_entries(list(svc._scan(force=True).values()))
        _ok("índice al día", not stale, f"{len(stale)} desactualizadas" if stale else "")
    except Exception as e:
        all_ok &= _ok("configuración válida", False, str(e))
        return False

    print("Audio")
    try:
        import sounddevice as sd
        devs = sd.query_devices()
        inputs = [d for d in devs if d["max_input_channels"] > 0]
        all_ok &= _ok("dispositivos de entrada", bool(inputs), ", ".join(d["name"] for d in inputs))
        try:
            di = sd.query_devices(kind="input")
            _info("micrófono por defecto", di["name"])
        except Exception:
            pass
        try:
            do = sd.query_devices(kind="output")
            _info("salida por defecto", do["name"])
        except Exception:
            pass
        from ..audio.capture import MicCapture
        cap = MicCapture(cfg.audio.sample_rate, cfg.audio.frame_ms, cfg.audio.input_device, cfg.audio.preroll_ms)
        try:
            cap.start()
            import numpy as np
            frames = [f for f in (cap.read(timeout=1.0) for _ in range(12)) if f is not None]
            cap.stop()
            level = max((float(np.abs(f).max()) for f in frames), default=0.0)
            if not frames:
                all_ok &= _ok("captura de micrófono (1 s)", False, "sin frames: dispositivo no disponible")
            elif level == 0.0:
                all_ok &= _ok("captura de micrófono (1 s)", False,
                              "el micrófono devuelve SILENCIO ABSOLUTO: casi seguro falta el permiso de micrófono para la app "
                              "de terminal que ejecuta jarvis (Ajustes > Privacidad y seguridad > Micrófono)")
            else:
                _ok("captura de micrófono (1 s)", True, f"{len(frames)} frames, nivel máximo {int(level)}")
        except Exception as e:
            all_ok &= _ok("captura de micrófono", False, str(e))
    except Exception as e:
        all_ok &= _ok("sounddevice", False, str(e))
    from ..audio.tts import list_spanish_voices
    voices = list_spanish_voices()
    names = {v["name"] for v in voices}
    all_ok &= _ok("voces TTS en español", bool(voices), ", ".join(sorted(names)) or "ninguna (instálalas en Ajustes > Accesibilidad > Contenido hablado)")
    _ok(f"voz configurada {cfg.tts.voice!r}", cfg.tts.voice in names, "" if cfg.tts.voice in names else "no instalada; se usará la primera disponible")

    print("Transcripción")
    cache = Path("~/.cache/huggingface/hub").expanduser()
    if cfg.stt.provider == "mlx_whisper":
        pat = "models--" + cfg.stt.model.replace("/", "--")
        model_dir = list(cache.glob(pat + "*")) if cache.exists() else []
        try:
            import mlx_whisper  # noqa: F401
            _ok("mlx-whisper instalado", True)
        except Exception as e:
            all_ok &= _ok("mlx-whisper instalado", False, str(e))
    else:
        model_dir = list(cache.glob(f"models--*faster-whisper-{cfg.stt.model}*")) if cache.exists() else []
    _ok(f"modelo STT «{cfg.stt.model}» ({cfg.stt.provider}) descargado", bool(model_dir),
        "" if model_dir else "se descargará en el primer uso (requiere red)")

    print("Palabra de activación")
    w = cfg.wake_word
    _info("proveedor", f"{w.provider} keyword={w.keyword_label!r} modelo={w.model_path!r} idioma={w.language} sensibilidad={w.sensitivity}")
    if w.provider == "openwakeword":
        try:
            import openwakeword
            res = Path(openwakeword.__file__).parent / "resources" / "models"
            have = list(res.glob(f"{w.model_path}*.onnx")) or ([Path(w.model_path)] if Path(w.model_path).exists() else [])
            all_ok &= _ok("modelo openWakeWord disponible", bool(have), str(have[0]) if have else "se descargará al iniciar `jarvis listen`")
        except Exception as e:
            all_ok &= _ok("openwakeword", False, str(e))
    elif w.provider == "porcupine":
        all_ok &= _ok("PICOVOICE_ACCESS_KEY", bool(os.environ.get("PICOVOICE_ACCESS_KEY")),
                      "presente" if os.environ.get("PICOVOICE_ACCESS_KEY") else "ausente: consíguela gratis en console.picovoice.ai y expórtala")
        try:
            import pvporcupine
            _ok("keyword integrado", w.model_path in pvporcupine.KEYWORDS or Path(w.model_path).exists(),
                f"integrados: {', '.join(sorted(pvporcupine.KEYWORDS))}")
        except Exception as e:
            _ok("pvporcupine", False, str(e))
    else:
        _info("detector", "desactivado: solo pulsar-para-hablar")
    _info("nota", "cambiar assistant.display_name no cambia el modelo acústico (wake_word.*)")

    if live:
        print("Conectividad (petición real)")
        try:
            r = asyncio.run(_live_check(cfg))
            all_ok &= _ok("respuesta de Claude", r["ok"], f"modelo={r.get('model')} coste~${r.get('cost') or 0:.4f} {r.get('error') or ''}")
        except Exception as e:
            all_ok &= _ok("respuesta de Claude", False, f"{type(e).__name__}: {e}")
    print("Resultado:", "todo correcto" if all_ok else "hay problemas (ver FALLO)")
    return bool(all_ok)


async def _live_check(cfg) -> dict:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, query
    from ..agent.auth import ensure_claude_code_auth
    ensure_claude_code_auth()
    kwargs = dict(system_prompt="Responde solo: ok", tools=[], allowed_tools=[], setting_sources=[], max_turns=1, permission_mode="dontAsk")
    if cfg.claude.model:
        kwargs["model"] = cfg.claude.model
    out = {"ok": False, "model": None, "cost": None, "error": None}
    async for m in query(prompt="di ok", options=ClaudeAgentOptions(**kwargs)):
        if isinstance(m, AssistantMessage):
            out["model"] = m.model
        if isinstance(m, ResultMessage):
            out["ok"] = not m.is_error
            out["cost"] = m.total_cost_usd
            if m.is_error:
                out["error"] = "; ".join(m.errors or []) or m.result
    return out
