"""Bounded inference on transient files with CSV and annotated PNG export."""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import psutil
from filelock import FileLock, Timeout
from PIL import Image, ImageDraw

from vision_workbench.core.access import Principal
from vision_workbench.core.domain import Box, Detection, Prediction, decide_quality
from vision_workbench.core.errors import ImportValidationError
from vision_workbench.datasets.image_validation import validate_image
from vision_workbench.datasets.import_service import Upload
from vision_workbench.datasets.limits import ImportLimits
from vision_workbench.datasets.pixels import export_png
from vision_workbench.inference.model_loader import resolve_model
from vision_workbench.infrastructure.processes import stop_process, worker_environment
from vision_workbench.ml.device import DeviceUnavailableError
from vision_workbench.storage.paths import confined_path
from vision_workbench.storage.repository import Repository
from vision_workbench.training.service import TrainingService

MAX_INFERENCE_IMAGES = 32
MAX_INFERENCE_BYTES = 128 * 1024**2
MAX_RESULT_BYTES = 128 * 1024**2


@dataclass(frozen=True)
class InferenceImage:
    """Transient annotated PNG and decision for one upload result."""

    name: str
    prediction: Prediction
    annotated: bytes


@dataclass(frozen=True)
class InferenceBatch:
    """Session-only upload results and generated CSV/ZIP downloads."""

    model_id: str
    threshold: float
    images: tuple[InferenceImage, ...]
    csv: bytes
    archive: bytes


def _annotate(path: Path, prediction: Prediction) -> bytes:
    """Draw selected boxes on a bounded export PNG without altering input pixels."""
    with Image.open(path) as source:
        source.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
        with source.convert("RGB") as image, BytesIO() as output:
            draw = ImageDraw.Draw(image)
            width, height = image.size
            for detection in prediction.detections:
                box = detection.box
                coordinates = (
                    box.x_min * width,
                    box.y_min * height,
                    box.x_max * width,
                    box.y_max * height,
                )
                draw.rectangle(
                    coordinates, outline="#ed334f", width=max(2, round(width / 400))
                )
                draw.text(
                    (coordinates[0] + 3, max(0, coordinates[1] - 15)),
                    f"defect {detection.score:.3f}",
                    fill="#ed334f",
                    stroke_width=1,
                    stroke_fill="white",
                )
            image.save(output, format="PNG")
            return output.getvalue()


def _csv_text(value: str) -> str:
    """Prevent upload filenames from becoming formulas when CSV is opened in a spreadsheet."""
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


def clean_inference_storage(data_dir: Path) -> None:
    """Only call while holding the app-wide inference lock."""
    parent = confined_path(data_dir, Path(".inference"))
    if not parent.exists():
        return
    for path in parent.glob("batch-*"):
        if (
            path.is_dir()
            and not path.is_symlink()
            and not path.is_junction()
            and path.resolve().parent == parent.resolve()
        ):
            shutil.rmtree(path)


class InferenceService:
    """UI/prelabel service running bounded file batches in an isolated child process."""

    def __init__(self, repository: Repository):
        self.repository = repository
        self.data_dir = repository.database.path.parent

    def run(
        self,
        model_id: str,
        uploads: list[Upload],
        threshold: float,
        *,
        actor: Principal,
    ) -> InferenceBatch:
        """Authorize a model and acquire the app-wide upload lock before staging files."""
        TrainingService(self.repository).authorize_threshold(
            model_id, threshold, actor=actor
        )
        try:
            with FileLock(str(self.data_dir / ".inference.lock"), timeout=0):
                clean_inference_storage(self.data_dir)
                return self._run(model_id, uploads, threshold, actor=actor)
        except Timeout:
            raise ValueError(
                "Eine andere Bildpruefung laeuft bereits. Bitte kurz warten."
            ) from None

    def _run(
        self,
        model_id: str,
        uploads: list[Upload],
        threshold: float,
        *,
        actor: Principal,
    ) -> InferenceBatch:
        """Validate uploads, supervise the child and export only still-authorized results."""
        spec = resolve_model(self.repository, model_id, actor)
        decide_quality((), threshold)
        if not 1 <= len(uploads) <= MAX_INFERENCE_IMAGES:
            raise ValueError("Bitte 1 bis 32 Bilder auswählen.")
        parent = self.data_dir / ".inference"
        parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix="batch-", dir=parent) as temporary:
            directory = Path(temporary)
            inputs = []
            names = []
            total = 0
            decoded_total = 0
            limits = ImportLimits()
            for index, upload in enumerate(uploads):
                raw = upload.stream.read(
                    min(limits.max_file_bytes, MAX_INFERENCE_BYTES - total) + 1
                )
                total += len(raw)
                if len(raw) > limits.max_file_bytes or total > MAX_INFERENCE_BYTES:
                    raise ImportValidationError(
                        "Die Inferenzbilder überschreiten das Größenlimit (25 MiB je Bild, 128 MiB insgesamt)."
                    )
                source = directory / f"{index:03d}.source"
                source.write_bytes(raw)
                checked = validate_image(source, upload.name, limits=limits)
                # Consistent raw-pixel orientation, RGB conversion and alpha white
                # background, exactly as used in the training dataset exporter.
                png = export_png(raw, checked.width, checked.height)
                decoded_total += len(png)
                if decoded_total > 256 * 1024**2:
                    raise ValueError(
                        "Die aufbereiteten Inferenzbilder überschreiten 256 MiB."
                    )
                image_path = directory / f"{index:03d}.png"
                image_path.write_bytes(png)
                source.unlink()
                inputs.append(image_path.name)
                names.append(checked.normalized_name)
            (directory / "request.json").write_text(
                json.dumps(
                    {
                        "weights": str(spec.weights),
                        "images": inputs,
                        "image_size": spec.image_size,
                    }
                ),
                encoding="utf-8",
            )
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "vision_workbench.inference.job",
                    str(directory),
                    str(os.getpid()),
                    str(psutil.Process().create_time()),
                ],
                env=worker_environment(directory),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=os.name != "nt",
            )
            try:
                code = process.wait(timeout=180)
            except subprocess.TimeoutExpired:
                stop_process(process)
                raise ValueError(
                    "Die Bildprüfung hat ihr Zeitlimit überschritten. Bitte weniger oder kleinere Bilder verwenden."
                ) from None
            except BaseException:
                stop_process(process)
                raise
            if code == 2:
                raise DeviceUnavailableError(
                    "Das angeforderte Device ist nicht verfügbar. VISION_DEVICE sowie CUDA-PyTorch und GPU-Zuweisung prüfen."
                )
            if code != 0:
                raise ValueError(
                    "Die Modellprüfung konnte nicht abgeschlossen werden. Bitte Modell und verfügbare Ressourcen prüfen."
                )
            result_path = directory / "detections.json"
            if result_path.stat().st_size > 16 * 1024**2:
                raise ValueError("Die Modellantwort überschreitet die erlaubte Größe.")
            results = json.loads(result_path.read_text(encoding="utf-8"))
            if not isinstance(results, list) or len(results) != len(inputs):
                raise ValueError("Die Modellantwort ist unvollständig.")
            rows = []
            output_images = []
            annotated_total = 0
            with BytesIO() as archive:
                with zipfile.ZipFile(
                    archive, "w", compression=zipfile.ZIP_STORED
                ) as output:
                    for index, (name, input_name, result) in enumerate(
                        zip(names, inputs, results)
                    ):
                        if not isinstance(result, list) or len(result) > 1000:
                            raise ValueError(
                                "Die Modellantwort enthält zu viele Fehlerbereiche."
                            )
                        prediction = decide_quality(
                            (
                                Detection(Box(**item["box"]), item["score"])
                                for item in result
                            ),
                            threshold,
                        )
                        annotated = _annotate(directory / input_name, prediction)
                        annotated_total += len(annotated)
                        if annotated_total > MAX_RESULT_BYTES:
                            raise ValueError(
                                "Die Ergebnisbilder überschreiten 128 MiB. Bitte weniger Bilder verwenden."
                            )
                        output_images.append(
                            InferenceImage(name, prediction, annotated)
                        )
                        output.writestr(
                            f"{index + 1:03d}-{Path(name).stem}.png", annotated
                        )
                        rows.append(
                            [
                                _csv_text(name),
                                prediction.label.display_name,
                                prediction.defect_score,
                                threshold,
                                len(prediction.detections),
                                json.dumps(
                                    [
                                        {
                                            "x_min": item.box.x_min,
                                            "y_min": item.box.y_min,
                                            "x_max": item.box.x_max,
                                            "y_max": item.box.y_max,
                                            "score": item.score,
                                        }
                                        for item in prediction.detections
                                    ]
                                ),
                                model_id,
                            ]
                        )
                    stream = StringIO(newline="")
                    writer = csv.writer(stream)
                    writer.writerow(
                        [
                            "filename",
                            "result",
                            "max_observed_defect_score",
                            "threshold",
                            "defect_count",
                            "boxes_normalized",
                            "model_version",
                        ]
                    )
                    writer.writerows(rows)
                    csv_bytes = stream.getvalue().encode("utf-8-sig")
                    output.writestr("results.csv", csv_bytes)
                archive_bytes = archive.getvalue()
            # A model archived while processing must not be returned to a user.
            if resolve_model(self.repository, model_id, actor) != spec:
                raise ValueError(
                    "Die Modellversion wurde während der Prüfung verändert."
                )
            return InferenceBatch(
                model_id, threshold, tuple(output_images), csv_bytes, archive_bytes
            )
