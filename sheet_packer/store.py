"""Remember the boxes drawn on each file, by full path.

Only paths, file size, modification time and box coordinates are stored.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .output import write_private


def default_path() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "sheet-packer" / "boxes.json"


class Store:
    def __init__(self, path: Path | None = None):
        self.path = path or default_path()
        self.files: dict = {}
        try:
            data = json.loads(self.path.read_text())
            if data.get("version") == 1 and isinstance(data.get("files"), dict):
                self.files = data["files"]
        except (OSError, ValueError):
            pass

    def get(self, source) -> dict | None:
        """Saved boxes for an unchanged file, as {page number: [boxes]}."""
        entry = self.files.get(str(source.path))
        if not entry:
            return None
        try:
            stamp = source.stamp()
            if any(entry.get(k) != v for k, v in stamp.items()):
                return None
            return {int(p): [tuple(float(v) for v in b) for b in boxes]
                    for p, boxes in entry.get("pages", {}).items()
                    if int(p) < source.doc.page_count and boxes}
        except (OSError, ValueError, TypeError):
            return None

    def put(self, source, boxes: dict) -> None:
        try:
            stamp = source.stamp()
        except OSError:
            return
        self.files[str(source.path)] = {
            **stamp,
            "pages": {str(p): [[round(v, 2) for v in b] for b in bs]
                      for p, bs in sorted(boxes.items()) if bs},
        }

    def save(self) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(self.path, json.dumps({"version": 1, "files": self.files},
                                            indent=1).encode())
