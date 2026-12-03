"""Weaver's local Magpie port selection."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from threading import Lock

DEFAULT_PORT = 3425
LOOPBACK = '127.0.0.1'
ENV_PORT = 'ROUNDTABLE_MAGPIE_PORT'


def valid_port(value: object) -> bool:
    return type(value) is int and 1 <= value <= 65535


def environment_port() -> int | None:
    raw = os.environ.get(ENV_PORT, '')
    if raw.isascii() and raw.isdecimal():
        digits = raw.lstrip('0')
        if 1 <= len(digits) <= 5 and valid_port(port := int(digits)):
            return port
    return None


class MagpieSettings:
    def __init__(self, directory: Path):
        self.path = directory / 'magpie-port.json'
        self.environment = environment_port()
        self.manual = self.read()
        self.lock = Lock()

    def read(self) -> int | None:
        try:
            with self.path.open('rb') as handle:
                raw = handle.read(32)
            value = json.loads(raw) if len(raw) < 32 else None
        except (OSError, ValueError):
            return None
        return value if valid_port(value) else None

    def save(self, port: int | None) -> None:
        with self.lock:
            if port is None:
                self.path.unlink(missing_ok=True)
            else:
                handle = tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False)
                temp = Path(handle.name)
                try:
                    with handle:
                        handle.write(str(port).encode('ascii'))
                        handle.flush()
                        os.fsync(handle.fileno())
                    os.replace(temp, self.path)
                finally:
                    temp.unlink(missing_ok=True)
            self.manual = port

    def selection(self) -> tuple[int | None, str]:
        if self.environment is not None:
            return self.environment, 'environment'
        manual = self.manual
        if manual is not None:
            return manual, 'manual'
        return None, 'default'
