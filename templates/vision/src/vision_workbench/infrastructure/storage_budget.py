"""Template-owned disk and browser-memory budgets; no platform API access."""

import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import psutil

from vision_workbench.core.errors import ImportValidationError

RESERVE_BYTES = 256 * 1024**2
DEFAULT_STORAGE_SIZE = "5Gi"  # Conservative compatibility for older deployments.


def storage_bytes(value: str) -> int:
    match = re.fullmatch(r"([1-9][0-9]*)(Mi|Gi)", value)
    if match is None:
        raise ValueError("VISION_STORAGE_SIZE muss eine Größe wie 5Gi oder 40Gi sein.")
    return int(match[1]) * 1024 ** (2 if match[2] == "Mi" else 3)


def _used_bytes(root: Path) -> int:
    total = 0
    seen = set()
    for parent, directories, files in os.walk(root, followlinks=False):
        directories[:] = [
            name
            for name in directories
            if not (Path(parent) / name).is_symlink()
            and not (Path(parent) / name).is_junction()
        ]
        for name in files:
            path = Path(parent) / name
            if path.is_symlink():
                continue
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            identity = (stat.st_dev, stat.st_ino)
            if identity in seen:
                continue
            seen.add(identity)
            total += stat.st_size
    return total


@dataclass(frozen=True)
class StorageReport:
    capacity: int
    used: int
    free: int


class StorageBudget:
    """Use both declared volume capacity and actual free space, counting hardlinks once."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.capacity = storage_bytes(
            os.environ.get("VISION_STORAGE_SIZE", DEFAULT_STORAGE_SIZE)
        )

    def report(self) -> StorageReport:
        used = _used_bytes(self.root)
        free = min(shutil.disk_usage(self.root).free, max(0, self.capacity - used))
        return StorageReport(self.capacity, used, max(0, free - RESERVE_BYTES))

    def ensure(self, additional: int, *, purpose: str) -> None:
        if additional < 0 or additional > self.report().free:
            raise ImportValidationError(
                f"Zu wenig Datenspeicher für {purpose}. Benötigt: {additional / 1024**2:.1f} MiB "
                "zusätzlich plus 256 MiB Reserve. Datenspeichergröße bei der Bereitstellung erhöhen "
                "oder einen kleineren Datensatz wählen."
            )

    def remote_limit(self, maximum: int) -> int:
        # The SDK archive, import copy and expanded staging can coexist.
        limit = min(maximum, self.report().free // 3)
        if limit < 1024**2:
            self.ensure(3 * 1024**2, purpose="einen Datensatz-Download")
        return limit


def browser_limits() -> tuple[int, int]:
    """Bound per-file and aggregate RAM uploads independently of remote imports."""
    memory = psutil.virtual_memory().total
    for path in (
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    ):
        try:
            value = Path(path).read_text().strip()
            if value.isdigit() and int(value) > 0:
                memory = min(memory, int(value))
        except OSError:
            pass
    # Streamlit buffers uploads in RAM. Keep the combined batch bounded as
    # well as each file; leave room for model training and upload copies.
    limit = max(1, min(512, memory // (4 * 1024**2)))
    return limit, limit
