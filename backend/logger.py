"""Structured JSON logger for CivicPulse (Agent 13)."""
from __future__ import annotations

import datetime as dt
import json
import sys
import threading

_LOCK = threading.Lock()
_LEVELS = {"DEBUG": 10, "INFO": 20, "WARN": 30, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}


class JsonLogger:
    def __init__(self, level: str = "INFO", enabled: bool = True):
        self.min_level = _LEVELS.get(level.upper(), 20)
        self.enabled = enabled

    def log(self, level: str, event: str, **fields) -> None:
        if not self.enabled or _LEVELS.get(level.upper(), 20) < self.min_level:
            return
        record = {
            "ts": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "level": level.upper(),
            "event": event,
            **fields,
        }
        line = json.dumps(record, default=str, ensure_ascii=False)
        with _LOCK:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()

    def debug(self, event: str, **fields) -> None:
        self.log("DEBUG", event, **fields)

    def info(self, event: str, **fields) -> None:
        self.log("INFO", event, **fields)

    def warn(self, event: str, **fields) -> None:
        self.log("WARN", event, **fields)

    def error(self, event: str, **fields) -> None:
        self.log("ERROR", event, **fields)
