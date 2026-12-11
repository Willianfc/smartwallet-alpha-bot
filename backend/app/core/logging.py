"""Logging central.

- Formato legivel no console e JSON em arquivo rotativo.
- Filtro de mascara de segredos: nenhuma chave privada, bearer ou api key
  pode aparecer em logs.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
import re
from pathlib import Path

# Padroes que NUNCA podem ir para o log.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Array JSON de 64 bytes (keypair Solana em formato Solana CLI)
    (re.compile(r"\[\s*\d+\s*(?:,\s*\d+\s*){63,}\]"), "[KEYPAIR_REDACTED]"),
    # Chave privada base58 de 64 bytes (~87-88 chars base58)
    (re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{86,88}\b"), "[SECRET_REDACTED]"),
    # Bearer tokens pump.fun
    (re.compile(r"pf_live_[A-Za-z0-9_\-]+"), "pf_live_[REDACTED]"),
    # Headers/params comuns de segredo
    (re.compile(r"(?i)(api[-_]?key|token|secret|authorization)([\"'\s:=]+)([^\s,\"'}]+)"),
     r"\1\2[REDACTED]"),
]


def mask_secrets(text: str) -> str:
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return text


class SecretMaskFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_secrets(str(record.msg))
        if record.args:
            record.args = tuple(
                mask_secrets(str(a)) if isinstance(a, str) else a for a in record.args
            )
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        ctx = getattr(record, "context", None)
        if ctx:
            payload["ctx"] = ctx
        return json.dumps(payload, ensure_ascii=False, default=str)


def setup_logging(log_dir: Path, level: str = "INFO") -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    root.handlers.clear()

    console = logging.StreamHandler()
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s", "%H:%M:%S"))
    console.addFilter(SecretMaskFilter())

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "swab.log", maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(JsonFormatter())
    file_handler.addFilter(SecretMaskFilter())

    root.addHandler(console)
    root.addHandler(file_handler)
    return logging.getLogger("swab")
