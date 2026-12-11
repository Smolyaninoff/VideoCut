"""Локальные настройки без замены явно заданных переменных окружения."""
import os
from pathlib import Path
import re
import shlex


def load_dotenv(path: Path | None = None):
    path = path or Path(__file__).resolve().parent.parent / '.env'
    if not path.is_file():
        return
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        match = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$', line)
        if not match:
            continue
        name, raw = match.groups()
        if name in os.environ:
            continue
        try:
            parts = shlex.split(raw, comments=True, posix=True)
        except ValueError:
            continue
        if len(parts) <= 1:
            os.environ[name] = parts[0] if parts else ''
