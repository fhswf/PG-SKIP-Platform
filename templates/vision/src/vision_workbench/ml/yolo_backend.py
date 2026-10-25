"""Replaceable detection backend using pinned YOLO26 pretrained weights."""

from __future__ import annotations

import csv
import math
import os
import shutil
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Callable

from vision_workbench.core.domain import Box, Detection, decide_quality
from vision_workbench.infrastructure.http.download import HTTPSDownloader
from vision_workbench.infrastructure.http.transport import DownloadLimits
from vision_workbench.ml.device import device_info
from vision_workbench.ml.parameters import TrainingParameters

ULTRALYTICS_VERSION = "8.4.158"
# Published GitHub release asset digests, checked 2026-09-28.
BASE_HASHES = {
    "yolo26n.pt": "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef",
    "yolo26s.pt": "646f8bc3fe0a656803d95c294f7852321748cb29d13466a1af8862e2db384a1b",
    "yolo26m.pt": "401cea9ab23ad19246ff7744859816bc599f350e93c9dd30367b6f0a0745d0b7",
    "yolo26l.pt": "9fe3c544f2b19bebad7ea41e76d7ad3d88b7c2f10d11d24430c5311f6b32db26",
}


def file_sha256(path: Path) -> str:
    """Stream a weight file checksum for training publication and inference integrity checks."""
    digest = sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def prepare_runtime(config_dir: Path) -> None:
    """Call before importing torch/ultralytics; never read a user's YOLO config."""
    config_dir.mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_CONFIG_DIR"] = str(config_dir)
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["YOLO_OFFLINE"] = "true"
    os.environ["MPLCONFIGDIR"] = str(config_dir / "matplotlib")
    os.environ["TORCHINDUCTOR_CACHE_DIR"] = str(config_dir / "torch")
    os.environ["MPLBACKEND"] = "Agg"
    os.environ["OMP_NUM_THREADS"] = "2"
    os.environ["MKL_NUM_THREADS"] = "2"


def _library():
    """Load the pinned detector library with automatic installs and tracking disabled."""
    import torch
    import ultralytics

    if ultralytics.__version__ != ULTRALYTICS_VERSION:
        raise RuntimeError(
            "Die installierte YOLO-Version entspricht nicht der festgelegten Version."
        )
    torch.set_num_threads(2)
    ultralytics.settings.update(
        {
            name: False
            for name in (
                "sync",
                "clearml",
                "comet",
                "dvc",
                "mlflow",
                "raytune",
                "tensorboard",
                "wandb",
                "vscode_msg",
                "openvino_msg",
            )
        }
    )
    return ultralytics.YOLO


def _base_weights(directory: Path, name: str) -> Path:
    """Download/cache only pinned pretrained artifacts and verify their published SHA."""
    expected = BASE_HASHES[name]
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / name
    if target.exists():
        if file_sha256(target) != expected:
            raise ValueError("Die Prüfsumme des vortrainierten Modells stimmt nicht.")
        return target
    temporary = directory / (name + ".part")
    try:
        with (
            HTTPSDownloader(limits=DownloadLimits(total_timeout=300)).open(
                f"https://github.com/ultralytics/assets/releases/download/v8.4.0/{name}",
                max_bytes=128 * 1024**2,
            ) as download,
            temporary.open("wb") as output,
        ):
            while chunk := download.read(1024 * 1024):
                output.write(chunk)
        if file_sha256(temporary) != expected:
            raise ValueError(
                "Die heruntergeladenen Modellgewichte besitzen eine unerwartete Prüfsumme."
            )
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _finite_metrics(values: dict) -> dict:
    """Keep serializable training metrics; nonfinite values become explicit missing data."""
    result = {}
    for key, value in values.items():
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        result[str(key)] = number if math.isfinite(number) else None
    return result


def _detections(result) -> tuple[Detection, ...]:
    """Convert YOLO output into normalized, validated single-defect domain detections."""
    if result.boxes is None:
        return ()
    detections = []
    for row, score, class_id in zip(
        result.boxes.xyxyn.cpu().tolist(),
        result.boxes.conf.cpu().tolist(),
        result.boxes.cls.cpu().tolist(),
    ):
        if int(class_id) != 0:
            continue
        coordinates = [max(0.0, min(1.0, float(value))) for value in row]
        if coordinates[0] >= coordinates[2] or coordinates[1] >= coordinates[3]:
            continue
        detections.append(Detection(Box(*coordinates), float(score)))
    return tuple(detections)


@dataclass(frozen=True)
class TrainingResult:
    """Job-local weights, actual device and metrics validated by the queue worker."""

    weights: Path
    device: str
    metrics: dict


class Predictor:
    """Load one detector per job/cache entry and share the actual YOLO call.

    Upload jobs, live frames and post-training image metrics use infer_image.
    Callers own authorization and concurrency; a YOLO instance is not shared
    between concurrent calls.
    """

    def __init__(self, weights: Path, *, hardware: dict | None = None):
        self.hardware = hardware if hardware is not None else device_info()
        self.model = _library()(str(weights), task="detect")
        if self.model.names != {0: "defect"}:
            raise ValueError("Das Modell besitzt nicht die erwartete Defektklasse.")

    def infer_image(self, image, *, image_size: int = 640) -> tuple[Detection, ...]:
        """Predict a file or RGB Pillow image without saving or logging pixels."""
        result = self.model.predict(
            str(image) if isinstance(image, Path) else image,
            imgsz=image_size,
            device=self.hardware["device"],
            conf=0.001,
            verbose=False,
            save=False,
            max_det=1000,
        )[0]
        return _detections(result)


class UltralyticsBackend:
    """Per-job training/batch adapter; the Predictor owns shared detector inference."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir

    def train(
        self,
        dataset: Path,
        manifest: dict,
        parameters: TrainingParameters,
        work_dir: Path,
        progress: Callable[[dict], None],
    ) -> TrainingResult:
        """Train pinned YOLO weights and evaluate the private snapshot on the resolved device."""
        YOLO = _library()
        hardware = device_info()
        device = hardware["device"]
        weights = _base_weights(self.data_dir / "base-models", parameters.base_model)
        model = YOLO(str(weights), task="detect")

        def epoch_finished(trainer) -> None:
            metrics = _finite_metrics(trainer.metrics or {})
            if trainer.tloss is not None:
                metrics.update(_finite_metrics(trainer.label_loss_items(trainer.tloss)))
            progress(
                {
                    "epoch": int(trainer.epoch) + 1,
                    "epochs": parameters.epochs,
                    "device": device,
                    "latest": metrics,
                }
            )

        model.add_callback("on_fit_epoch_end", epoch_finished)
        batch = parameters.batch_size
        if batch == -1 and device == "cpu":
            batch = 4
        model.train(
            data=str(dataset / "data.yaml"),
            epochs=parameters.epochs,
            imgsz=parameters.image_size,
            batch=batch,
            lr0=parameters.learning_rate,
            optimizer="AdamW",
            patience=parameters.patience,
            seed=parameters.seed,
            deterministic=True,
            workers=0,
            device=device,
            project=str(work_dir),
            name="fit",
            exist_ok=False,
            pretrained=True,
            single_cls=False,
            cache=False,
            plots=False,
            verbose=False,
            save=True,
            amp=device != "cpu",
        )
        if model.names != {0: "defect"}:
            raise ValueError(
                "Das trainierte Modell besitzt nicht die erwartete Defektklasse."
            )
        best = Path(model.trainer.best)
        if not best.is_file():
            raise RuntimeError("Das Training hat keine Modellgewichte erzeugt.")
        exported = work_dir / "model.pt"
        shutil.copyfile(best, exported)
        metrics = {
            "hardware": hardware,
            "base_model": parameters.base_model,
            "base_sha256": BASE_HASHES[parameters.base_model],
            "ultralytics": ULTRALYTICS_VERSION,
            "effective_batch": int(model.trainer.batch_size),
            "validation": _finite_metrics(model.trainer.metrics or {}),
            "history": [],
        }
        csv_path = Path(model.trainer.csv)
        if csv_path.is_file():
            with csv_path.open(encoding="utf-8", newline="") as stream:
                metrics["history"] = [
                    _finite_metrics({key.strip(): value for key, value in row.items()})
                    for row in csv.DictReader(stream)
                ]
        evaluated = Predictor(exported, hardware=hardware)
        for split in ("val", "test"):
            members = [image for image in manifest["images"] if image["split"] == split]
            if not members:
                continue
            if split == "test":
                detection_metrics = evaluated.model.val(
                    data=str(dataset / "data.yaml"),
                    split="test",
                    imgsz=parameters.image_size,
                    batch=max(1, batch),
                    device=device,
                    workers=0,
                    plots=False,
                    verbose=False,
                    project=str(work_dir),
                    name="test-evaluation",
                )
                metrics["test"] = _finite_metrics(detection_metrics.results_dict)
            confusion = {
                "true_good_predicted_good": 0,
                "true_good_predicted_bad": 0,
                "true_bad_predicted_good": 0,
                "true_bad_predicted_bad": 0,
            }
            for member in members:
                prediction = decide_quality(
                    evaluated.infer_image(
                        dataset / member["image_path"], image_size=parameters.image_size
                    ),
                    parameters.evaluation_threshold,
                )
                confusion[
                    f"true_{member['label']}_predicted_{prediction.label.value}"
                ] += 1
            tn, fp, fn, tp = (
                confusion[key]
                for key in (
                    "true_good_predicted_good",
                    "true_good_predicted_bad",
                    "true_bad_predicted_good",
                    "true_bad_predicted_bad",
                )
            )
            metrics[f"image_{split}"] = {
                "threshold": parameters.evaluation_threshold,
                "count": len(members),
                "confusion": confusion,
                "accuracy": (tp + tn) / len(members),
                "precision_bad": tp / (tp + fp) if tp + fp else None,
                "recall_bad": tp / (tp + fn) if tp + fn else None,
            }
        return TrainingResult(exported, device, metrics)

    def predict(
        self, weights: Path, images: list[Path], *, image_size: int = 640
    ) -> tuple[tuple[Detection, ...], ...]:
        """Load one Predictor for an isolated upload batch, including prelabel requests."""
        predictor = Predictor(weights)
        return tuple(
            predictor.infer_image(path, image_size=image_size) for path in images
        )
