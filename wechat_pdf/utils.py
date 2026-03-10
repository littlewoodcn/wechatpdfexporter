from __future__ import annotations

import hashlib
import re
from pathlib import Path


INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]+')
MULTISPACE = re.compile(r"\s+")


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def slugify(value: str) -> str:
    cleaned = value.strip()
    cleaned = INVALID_FILENAME_CHARS.sub("-", cleaned)
    cleaned = MULTISPACE.sub("-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned.strip("-. ") or "article"


def stable_suffix(value: str, length: int = 8) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]

