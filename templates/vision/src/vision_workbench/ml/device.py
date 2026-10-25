"""Select hardware for training jobs, upload inference and live predictors.

Only this module probes PyTorch. VISION_DEVICE is operator configuration, not
a deployment GPU reservation. CPU wheels remain the standard image.
"""

import os
from functools import lru_cache


class DeviceUnavailableError(ValueError):
    """An explicit hardware request cannot be fulfilled by this container."""


@lru_cache(maxsize=1)
def _hardware() -> dict:
    """Probe immutable container hardware once per process, importing PyTorch lazily."""
    import torch

    available = bool(torch.version.cuda and torch.cuda.is_available())
    return {
        "cuda_available": available,
        "cuda_name": torch.cuda.get_device_name(0) if available else None,
        "cuda_version": torch.version.cuda,
        "torch": str(torch.__version__),
    }


def device_info(requested: str | None = None) -> dict:
    """Resolve auto/cpu/cuda consistently in every Vision process.

    Auto chooses CUDA only when both the wheel and a visible GPU support it.
    Explicit CUDA fails closed; no UI may label CPU work as GPU work.
    """
    requested = (
        requested if requested is not None else os.environ.get("VISION_DEVICE", "auto")
    )
    if requested not in {"auto", "cpu", "cuda"}:
        raise DeviceUnavailableError("VISION_DEVICE muss auto, cpu oder cuda sein.")
    hardware = _hardware()
    if requested == "cuda" and not hardware["cuda_available"]:
        raise DeviceUnavailableError(
            "CUDA wurde angefordert, ist aber nicht verfügbar. CUDA-PyTorch und eine zugewiesene GPU sind erforderlich."
        )
    cuda = requested != "cpu" and hardware["cuda_available"]
    return {
        "device": "cuda:0" if cuda else "cpu",
        "name": hardware["cuda_name"] if cuda else "CPU",
        "torch": hardware["torch"],
        "cuda_available": hardware["cuda_available"],
        "cuda_version": hardware["cuda_version"],
    }


def main() -> None:
    """Write a small hardware/error report for the training UI before queue work."""
    import json
    import sys
    from pathlib import Path

    directory = Path(sys.argv[1]).resolve()
    try:
        report = device_info()
    except DeviceUnavailableError as exc:
        report = {"error": str(exc)}
    temporary = directory / "runtime.json.part"
    temporary.write_text(json.dumps(report, allow_nan=False), encoding="utf-8")
    temporary.replace(directory / "runtime.json")


if __name__ == "__main__":
    main()
