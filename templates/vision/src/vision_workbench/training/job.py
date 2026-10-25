"""One training job: verify snapshot, train on a private copy, write result."""

import json
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from filelock import FileLock

from vision_workbench.core.access import Principal, Role
from vision_workbench.datasets.snapshots import SnapshotService
from vision_workbench.infrastructure.processes import watch_parent
from vision_workbench.infrastructure.storage_budget import StorageBudget
from vision_workbench.ml.yolo_backend import UltralyticsBackend, prepare_runtime
from vision_workbench.storage.database import Database
from vision_workbench.storage.repository import Repository
from vision_workbench.training.service import TrainingService

_WORKER = Principal("training-worker", Role.DEVELOPER)


def run_job(data_dir: Path, run_id: str) -> None:
    """Verify and privately copy the selected snapshot; train and atomically publish a report."""
    repository = Repository(Database(data_dir / "vision.db"))
    run = TrainingService(repository).get(run_id, actor=_WORKER)
    if run.status != "running":
        raise ValueError("Der Trainingslauf ist nicht aktiv.")
    work_dir = data_dir / "runs" / run.id
    snapshot = SnapshotService(repository).verify(run.dataset_id, actor=_WORKER)
    required = sum(artifact["bytes"] for artifact in snapshot.manifest["artifacts"])
    StorageBudget(data_dir).ensure(
        required + 256 * 1024**2, purpose="Trainingskopie und Modellartefakte"
    )
    if shutil.disk_usage(data_dir).free < required + 256 * 1024**2:
        raise ValueError(
            "Zu wenig freier Speicher für Trainingskopie und Modellartefakte."
        )
    prepare_runtime(work_dir / ".yolo")

    def progress(metrics: dict) -> None:
        with repository.database.transaction(write=True) as connection:
            connection.execute(
                "UPDATE training_runs SET metrics_json=?,device=? WHERE id=? AND status='running'",
                (json.dumps(metrics, allow_nan=False), metrics.get("device"), run.id),
            )

    with TemporaryDirectory(prefix=".dataset-", dir=work_dir) as temporary:
        dataset = Path(temporary) / "dataset"
        shutil.copytree(snapshot.path, dataset)
        # Check the copy itself before passing paths to a third-party decoder.
        SnapshotService._verify_files(snapshot.version, dataset)
        result = UltralyticsBackend(data_dir).train(
            dataset, snapshot.manifest, run.parameters, work_dir, progress
        )
        payload = {"device": result.device, "metrics": result.metrics}
        temporary_result = work_dir / "result.json.part"
        temporary_result.write_text(
            json.dumps(payload, allow_nan=False), encoding="utf-8"
        )
        temporary_result.replace(work_dir / "result.json")


def main() -> None:
    """Watch the owning worker and hold the execution lock for one isolated training job."""
    data_dir = Path(sys.argv[1]).resolve()
    run_id = sys.argv[2]
    watch_parent(int(sys.argv[3]), float(sys.argv[4]))
    with FileLock(str(data_dir / ".training-execution.lock"), timeout=10):
        run_job(data_dir, run_id)


if __name__ == "__main__":
    main()
