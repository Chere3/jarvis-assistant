"""Registro técnico con rotación. Nunca registra secretos ni contenido sensible innecesario."""
from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

_SECRET_RE = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{8,}|[A-Za-z0-9+/=]{40,})")


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if _SECRET_RE.search(msg):
            record.msg = _SECRET_RE.sub("[redactado]", msg)
            record.args = ()
        return True


def setup_logging(log_dir: Path, level: str = "INFO", name: str = "jarvis") -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if logger.handlers:
        return logger
    fh = logging.handlers.RotatingFileHandler(log_dir / f"{name}.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    fh.addFilter(RedactFilter())
    logger.addHandler(fh)
    logger.propagate = False
    return logger
