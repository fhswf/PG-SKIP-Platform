"""Isolated inference process; all image files belong to one temporary batch."""

import json
import sys
from dataclasses import asdict
from pathlib import Path

from vision_workbench.infrastructure.processes import watch_parent
from vision_workbench.ml.device import DeviceUnavailableError
from vision_workbench.ml.yolo_backend import UltralyticsBackend, prepare_runtime


def main() -> None:
    """Watch the parent, predict one temporary upload batch and write bounded detections."""
    directory = Path(sys.argv[1]).resolve()
    watch_parent(int(sys.argv[2]), float(sys.argv[3]))
    prepare_runtime(directory / ".yolo")
    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    results = UltralyticsBackend(directory).predict(
        Path(request["weights"]),
        [directory / name for name in request["images"]],
        image_size=request["image_size"],
    )
    (directory / "detections.json").write_text(
        json.dumps(
            [[asdict(item) for item in result] for result in results], allow_nan=False
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    try:
        main()
    except DeviceUnavailableError:
        raise SystemExit(2) from None
