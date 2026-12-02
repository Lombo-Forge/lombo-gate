"""Which held requests the admin has already been told about, so each is announced once, and whether approvals
are paused for low disk space (the pause has a resume margin, so it must be remembered between rounds)."""

import json
import os
from pathlib import Path


def load(path: str) -> set[int]:
    try:
        return {int(i) for i in json.loads(Path(path).read_text(encoding="utf-8"))["told"]}
    except (OSError, ValueError, KeyError, TypeError):
        return set()  # worst case: one repeat alert


def paused(path: str) -> bool:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8")).get("paused") is True
    except (OSError, ValueError, AttributeError):
        return False  # worst case: approvals resume one round early


def save(path: str, told: set[int], paused: bool = False) -> None:
    tmp = Path(path + ".tmp")
    tmp.write_text(json.dumps({"told": sorted(told), "paused": paused}), encoding="utf-8")
    os.replace(tmp, path)
