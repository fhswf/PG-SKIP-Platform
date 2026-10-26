"""Single-consumer persistent queue; training never runs in Streamlit's process."""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

import psutil
from filelock import FileLock, Timeout

from vision_workbench.infrastructure.processes import stop_process, worker_environment
from vision_workbench.ml.yolo_backend import file_sha256
from vision_workbench.storage.database import Database
from vision_workbench.storage.repository import Repository
from vision_workbench.training.service import now

MAX_LOG_BYTES = 4 * 1024**2


def _capture_log(stream, path: Path) -> None:
    """Drain child output continuously while keeping the persisted training log bounded."""
    with stream, path.open("wb") as output:
        while chunk := stream.read(8192):
            if output.tell() + len(chunk) > MAX_LOG_BYTES:
                output.seek(0)
                output.truncate()
                output.write(b"[Earlier log output omitted: size limit reached]\n")
            output.write(chunk)
            output.flush()


def _run_directory(data_dir: Path, identifier: str) -> Path:
    if not re.fullmatch("[0-9a-f]{32}", identifier):
        raise ValueError("Ungültiger Trainingslauf.")
    path = data_dir / "runs" / identifier
    if (
        not path.resolve().is_relative_to(data_dir.resolve())
        or path.is_symlink()
        or path.is_junction()
    ):
        raise ValueError("Ungültiger Trainingspfad.")
    return path


class QueueWorker:
    """One app-lifetime consumer supervising isolated jobs from the persistent SQLite queue."""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir.resolve()
        self.repository = Repository(Database(self.data_dir / "vision.db"))
        self.stopping = Event()

    def _recover(self) -> None:
        # An orphan job keeps its execution lock until its parent watcher exits.
        with FileLock(str(self.data_dir / ".training-execution.lock"), timeout=10):
            with self.repository.database.transaction(write=True) as connection:
                connection.execute(
                    "UPDATE training_runs SET status='cancelled',ended_at=? WHERE status='cancelling'",
                    (now(),),
                )
                connection.execute(
                    "UPDATE training_runs SET status='failed',ended_at=?,error=? WHERE status='running'",
                    (
                        now(),
                        "Der Worker wurde unterbrochen. Der Lauf kann erneut gestartet werden.",
                    ),
                )

    def _claim(self) -> str | None:
        """Atomically claim the oldest queued run only when no other run is active."""
        with self.repository.database.transaction(write=True) as connection:
            if connection.execute(
                "SELECT 1 FROM training_runs WHERE status IN ('running','cancelling')"
            ).fetchone():
                return None
            row = connection.execute(
                "SELECT id FROM training_runs WHERE status='queued' ORDER BY created_at,id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE training_runs SET status='running',started_at=? WHERE id=?",
                (now(), row["id"]),
            )
            return row["id"]

    def _finish(self, run_id: str, code: int) -> None:
        """Validate job artifacts before atomically recording success and a draft model."""
        directory = _run_directory(self.data_dir, run_id)
        result = None
        digest = None
        if code == 0:
            try:
                path = directory / "result.json"
                if path.stat().st_size > 8 * 1024**2:
                    raise ValueError("Trainingsbericht zu groß.")
                result = json.loads(path.read_text(encoding="utf-8"))
                if (
                    not isinstance(result, dict)
                    or not isinstance(result.get("device"), str)
                    or not result["device"]
                    or not isinstance(result.get("metrics"), dict)
                ):
                    raise ValueError("Unvollständiger Trainingsbericht.")
                weights = directory / "model.pt"
                if (
                    not weights.is_file()
                    or weights.is_symlink()
                    or weights.stat().st_size > 1024**3
                ):
                    raise ValueError("Ungültige Modellgewichte.")
                digest = file_sha256(weights)
                json.dumps(result, allow_nan=False)
            except (OSError, ValueError, TypeError):
                result = None
        with self.repository.database.transaction(write=True) as connection:
            row = connection.execute(
                "SELECT * FROM training_runs WHERE id=?", (run_id,)
            ).fetchone()
            if row["status"] == "cancelling":
                connection.execute(
                    "UPDATE training_runs SET status='cancelled',ended_at=? WHERE id=?",
                    (now(), run_id),
                )
            elif row["status"] == "running" and result is not None:
                connection.execute(
                    "UPDATE training_runs SET status='succeeded',ended_at=?,device=?,metrics_json=? WHERE id=?",
                    (
                        now(),
                        result["device"],
                        json.dumps(result["metrics"], allow_nan=False),
                        run_id,
                    ),
                )
                connection.execute(
                    "INSERT INTO model_versions(id,run_id,project_id,status,weights_sha256,created_at) VALUES (?,?,?,'draft',?,?)",
                    (uuid4().hex, run_id, row["project_id"], digest, now()),
                )
            elif row["status"] == "running":
                connection.execute(
                    "UPDATE training_runs SET status='failed',ended_at=?,error=? WHERE id=?",
                    (
                        now(),
                        "Training fehlgeschlagen oder unterbrochen. Details stehen im Laufprotokoll.",
                        run_id,
                    ),
                )

    def execute(self, run_id: str) -> None:
        """Launch one claimed job, bound its logs, observe cancellation and finalize its state."""
        directory = _run_directory(self.data_dir, run_id)
        process = None
        logger = None
        created = False
        try:
            directory.mkdir(parents=True, exist_ok=False)
            created = True
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "vision_workbench.training.job",
                    str(self.data_dir),
                    run_id,
                    str(os.getpid()),
                    str(psutil.Process().create_time()),
                ],
                cwd=directory,
                env=worker_environment(self.data_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
            )
            logger = Thread(
                target=_capture_log,
                args=(process.stdout, directory / "training.log"),
                daemon=True,
            )
            logger.start()
            while process.poll() is None:
                with self.repository.database.transaction() as connection:
                    status = connection.execute(
                        "SELECT status FROM training_runs WHERE id=?", (run_id,)
                    ).fetchone()[0]
                if self.stopping.is_set() or status == "cancelling":
                    stop_process(process)
                    break
                self.stopping.wait(0.5)
            logger.join(timeout=5)
            self._finish(run_id, process.returncode)
        except Exception:
            if process is not None:
                stop_process(process)
            self._finish(run_id, 1)
        finally:
            if process is not None and process.poll() is None:
                stop_process(process)
            if logger is not None:
                logger.join(timeout=5)
            # Never clean a pre-existing directory when setup failed.
            for path in directory.glob(".dataset-*") if created else ():
                if (
                    path.is_dir()
                    and not path.is_symlink()
                    and not path.is_junction()
                    and path.resolve().parent == directory.resolve()
                ):
                    shutil.rmtree(path)

    def run(self) -> None:
        """Hold the worker lock, recover interrupted runs, probe hardware and consume the queue."""
        with FileLock(str(self.data_dir / ".training-worker.lock"), timeout=0):
            self._recover()
            try:
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "vision_workbench.ml.device",
                        str(self.data_dir),
                    ],
                    env=worker_environment(self.data_dir),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                # This probe only populates the UI. Every training job determines
                # its device independently; a slow probe must not stop the queue.
                print(
                    "Geräteanzeige nicht verfügbar; das Trainingsgerät wird pro Lauf ermittelt."
                )
            while not self.stopping.is_set():
                identifier = self._claim()
                if identifier is None:
                    self.stopping.wait(1)
                else:
                    self.execute(identifier)


def main() -> None:
    """Handle shutdown signals and start the single worker for the configured data volume."""
    worker = QueueWorker(Path(sys.argv[1]))
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: worker.stopping.set())
    try:
        worker.run()
    except Timeout:
        raise SystemExit(
            "Ein Trainingsworker ist bereits aktiv oder beendet gerade einen Lauf."
        ) from None


if __name__ == "__main__":
    main()
