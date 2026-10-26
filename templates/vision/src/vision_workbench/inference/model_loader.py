"""Authorize persisted model versions before reusing an in-memory YOLO predictor.

Upload batches resolve the same model specification before their isolated job.
The live UI shares one bounded runtime per app process; authorization is never
cached. No images, predictions or identities are retained by the model cache.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from vision_workbench.core.access import Principal
from vision_workbench.ml.device import device_info
from vision_workbench.ml.parameters import TrainingParameters
from vision_workbench.ml.yolo_backend import Predictor, file_sha256, prepare_runtime
from vision_workbench.storage.paths import confined_path
from vision_workbench.storage.repository import Repository
from vision_workbench.training.service import TrainingService


@dataclass(frozen=True)
class ModelSpec:
    """Verified weights and training resolution, resolved through TrainingService."""

    model_id: str
    weights: Path
    digest: str
    image_size: int


def resolve_model(repository: Repository, model_id: str, actor: Principal) -> ModelSpec:
    """Recheck visibility, training parameters and weight integrity on every use."""
    model = TrainingService(repository).get_model(model_id, actor=actor)
    with repository.database.transaction() as connection:
        row = connection.execute(
            "SELECT parameters_json FROM training_runs WHERE id=?", (model.run_id,)
        ).fetchone()
    if row is None:
        raise ValueError("Die Trainingsparameter des Modells fehlen.")
    parameters = TrainingParameters(**json.loads(row["parameters_json"]))
    weights = confined_path(
        repository.database.path.parent, Path("runs") / model.run_id / "model.pt"
    )
    if (
        not weights.is_file()
        or not 0 < weights.stat().st_size <= 1024**3
        or file_sha256(weights) != model.weights_sha256
    ):
        raise ValueError("Die Modellgewichte fehlen oder wurden verändert.")
    return ModelSpec(model.id, weights, model.weights_sha256, parameters.image_size)


class RuntimeBusyError(ValueError):
    """Another stream is using the bounded live detector; retry with a fresh frame."""


class ModelRuntime:
    """Keep at most one loaded live model in the Streamlit process.

    A nonblocking lock admits one prediction globally and queues none. The cache
    key includes model ID, weight SHA and device. Each frame checks rights and
    hashes before and after prediction, including on cache hits. Eviction drops
    the old predictor before loading another model.
    """

    def __init__(self, repository: Repository):
        self.repository = repository
        self._lock = Lock()
        self._key = None
        self._predictor = None
        self._configuration = None

    def clear(self) -> None:
        """Release cached weights when idle; never interrupt another user's frame."""
        if self._lock.acquire(blocking=False):
            try:
                self._key = self._predictor = None
            finally:
                self._lock.release()

    def infer_image(self, model_id: str, image, *, actor: Principal):
        """Return detections and hardware for a memory-only RGB frame.

        Raises on revoked access, damaged weights or unavailable hardware.
        Contention is recoverable and does not retain the rejected frame.
        """
        if not self._lock.acquire(blocking=False):
            raise RuntimeBusyError(
                "Die Bildprüfung ist beschäftigt; das nächste aktuelle Frame wird versucht."
            )
        try:
            spec = resolve_model(self.repository, model_id, actor)
            hardware = device_info()
            key = (spec.model_id, spec.digest, hardware["device"])
            if key != self._key:
                self._key = self._predictor = None
                if self._configuration is None:
                    self._configuration = TemporaryDirectory(
                        prefix="vision-live-runtime-"
                    )
                    prepare_runtime(Path(self._configuration.name))
                self._predictor = Predictor(spec.weights, hardware=hardware)
                self._key = key
            detections = self._predictor.infer_image(
                image, image_size=min(640, spec.image_size)
            )
            if resolve_model(self.repository, model_id, actor) != spec:
                raise ValueError(
                    "Die Modellversion wurde während der Prüfung verändert."
                )
            return detections, hardware
        except Exception:
            self._key = self._predictor = None
            raise
        finally:
            self._lock.release()
