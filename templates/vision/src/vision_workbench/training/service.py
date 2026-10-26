"""Validated training controls and persisted queue/model records."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from uuid import uuid4

from vision_workbench.core.access import (
    Principal,
    Role,
    require_developer,
    transition_model_status,
    visible_model_statuses,
)
from vision_workbench.core.domain import ModelStatus, decide_quality
from vision_workbench.ml.parameters import TrainingParameters
from vision_workbench.storage.repository import Repository


@dataclass(frozen=True)
class TrainingRun:
    """Persistent queue state read by worker control and the training monitor."""

    id: str
    project_id: str
    dataset_id: str
    status: str
    parameters: TrainingParameters
    created_at: str
    started_at: str | None
    ended_at: str | None
    device: str | None
    error: str | None
    metrics: dict
    retry_of: str | None


@dataclass(frozen=True)
class ModelVersion:
    """Weight checksum and human-controlled lifecycle for one successful training run."""

    id: str
    run_id: str
    project_id: str
    status: ModelStatus
    weights_sha256: str
    created_at: str


def now() -> str:
    """Timestamp queue and lifecycle persistence consistently in UTC."""
    return datetime.now(timezone.utc).isoformat()


def _run(row) -> TrainingRun:
    values = dict(row)
    values["parameters"] = TrainingParameters(
        **json.loads(values.pop("parameters_json"))
    )
    values["metrics"] = json.loads(values.pop("metrics_json"))
    return TrainingRun(**values)


def _model(row) -> ModelVersion:
    values = dict(row)
    values["status"] = ModelStatus(values["status"])
    return ModelVersion(**values)


class TrainingService:
    """UI/worker facade for authorized queue operations and model visibility."""

    def __init__(self, repository: Repository):
        self.repository = repository

    def enqueue(
        self,
        dataset_id: str,
        parameters: TrainingParameters,
        *,
        actor: Principal,
        retry_of: str | None = None,
    ) -> TrainingRun:
        """Authorize, validate snapshot identity and atomically append a bounded queued run."""
        require_developer(actor)
        if not isinstance(parameters, TrainingParameters):
            raise ValueError("Ungültige Trainingsparameter.")
        with self.repository.database.transaction(write=True) as connection:
            dataset = connection.execute(
                "SELECT * FROM dataset_versions WHERE id = ?", (dataset_id,)
            ).fetchone()
            if dataset is None:
                raise KeyError("Datensatz-Version nicht gefunden.")
            if (
                connection.execute(
                    "SELECT count(*) FROM training_runs WHERE status IN ('queued','running','cancelling')"
                ).fetchone()[0]
                >= 20
            ):
                raise ValueError("Die Trainingswarteschlange enthält bereits 20 Läufe.")
            if retry_of is not None:
                old = connection.execute(
                    "SELECT * FROM training_runs WHERE id = ?", (retry_of,)
                ).fetchone()
                if (
                    old is None
                    or old["status"] not in {"failed", "cancelled"}
                    or old["dataset_id"] != dataset_id
                ):
                    raise ValueError(
                        "Nur fehlgeschlagene oder abgebrochene Läufe können wiederholt werden."
                    )
            identifier = uuid4().hex
            connection.execute(
                """INSERT INTO training_runs
                (id,project_id,dataset_id,status,parameters_json,created_at,metrics_json,retry_of)
                VALUES (?,?,?,'queued',?,?, '{}',?)""",
                (
                    identifier,
                    dataset["project_id"],
                    dataset_id,
                    json.dumps(asdict(parameters), allow_nan=False),
                    now(),
                    retry_of,
                ),
            )
            return _run(
                connection.execute(
                    "SELECT * FROM training_runs WHERE id = ?", (identifier,)
                ).fetchone()
            )

    def get(self, run_id: str, *, actor: Principal) -> TrainingRun:
        """Read one training run for a developer or the internal worker identity."""
        require_developer(actor)
        with self.repository.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM training_runs WHERE id = ?", (run_id,)
            ).fetchone()
        if row is None:
            raise KeyError("Trainingslauf nicht gefunden.")
        return _run(row)

    def list_runs(
        self, project_id: str, *, actor: Principal
    ) -> tuple[TrainingRun, ...]:
        """Return the latest project runs for the developer's comparison view."""
        require_developer(actor)
        with self.repository.database.transaction() as connection:
            return tuple(
                _run(row)
                for row in connection.execute(
                    "SELECT * FROM training_runs WHERE project_id = ? ORDER BY created_at DESC, id LIMIT 100",
                    (project_id,),
                )
            )

    def cancel(self, run_id: str, *, actor: Principal) -> None:
        """Cancel queued work immediately or request termination of an active job."""
        require_developer(actor)
        with self.repository.database.transaction(write=True) as connection:
            row = connection.execute(
                "SELECT status FROM training_runs WHERE id = ?", (run_id,)
            ).fetchone()
            if row is None:
                raise KeyError("Trainingslauf nicht gefunden.")
            if row["status"] == "queued":
                connection.execute(
                    "UPDATE training_runs SET status='cancelled',ended_at=? WHERE id=?",
                    (now(), run_id),
                )
            elif row["status"] == "running":
                connection.execute(
                    "UPDATE training_runs SET status='cancelling' WHERE id=?", (run_id,)
                )

    def retry(self, run_id: str, *, actor: Principal) -> TrainingRun:
        """Enqueue a new run from failed/cancelled work, retaining the original record."""
        run = self.get(run_id, actor=actor)
        return self.enqueue(
            run.dataset_id, run.parameters, actor=actor, retry_of=run.id
        )

    def list_models(
        self, *, actor: Principal, include_archived: bool = False
    ) -> tuple[ModelVersion, ...]:
        """Filter selectable versions through the shared role policy; archive viewing is developer-only."""
        statuses = set(visible_model_statuses(actor))
        if include_archived:
            require_developer(actor)
            statuses.add(ModelStatus.ARCHIVED)
        with self.repository.database.transaction() as connection:
            rows = connection.execute(
                "SELECT * FROM model_versions ORDER BY created_at DESC,id"
            ).fetchall()
        return tuple(
            _model(row) for row in rows if ModelStatus(row["status"]) in statuses
        )

    def get_model(self, model_id: str, *, actor: Principal) -> ModelVersion:
        """Recheck the authoritative model status on each inference request and completion."""
        with self.repository.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM model_versions WHERE id=?", (model_id,)
            ).fetchone()
        if row is None or ModelStatus(row["status"]) not in visible_model_statuses(
            actor
        ):
            raise PermissionError("Diese Modellversion ist nicht verfügbar.")
        return _model(row)

    def operating_threshold(self, model_id: str, *, actor: Principal) -> float:
        """Resolve approved production settings, or evaluated settings for a draft."""
        model = self.get_model(model_id, actor=actor)
        with self.repository.database.transaction() as connection:
            review = connection.execute(
                "SELECT threshold FROM model_release_reviews WHERE model_id=?",
                (model_id,),
            ).fetchone()
            row = connection.execute(
                "SELECT parameters_json FROM training_runs WHERE id=?", (model.run_id,)
            ).fetchone()
        if review is not None:
            return float(review["threshold"])
        if model.status is ModelStatus.RELEASED:
            raise PermissionError(
                "Für dieses Modell fehlt die freigegebene Betriebskonfiguration."
            )
        if row is None:
            raise ValueError("Die Trainingsparameter des Modells fehlen.")
        return TrainingParameters(
            **json.loads(row["parameters_json"])
        ).evaluation_threshold

    def authorize_threshold(
        self, model_id: str, threshold: float, *, actor: Principal
    ) -> float:
        """Enforce the approved threshold below the UI for upload and camera inference."""
        decide_quality((), threshold)
        approved = self.operating_threshold(model_id, actor=actor)
        if actor.role is Role.USER and threshold != approved:
            raise PermissionError(
                "Anwender müssen den freigegebenen Defekt-Threshold verwenden."
            )
        return threshold

    def release_review(self, model_id: str, *, actor: Principal) -> dict | None:
        """Expose approval evidence only to developers, without modifying a release."""
        require_developer(actor)
        with self.repository.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM model_release_reviews WHERE model_id=?", (model_id,)
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["evidence"] = json.loads(result.pop("evidence_json"))
        return result

    def set_model_status(
        self,
        model_id: str,
        expected: ModelStatus,
        target: ModelStatus,
        *,
        actor: Principal,
    ) -> None:
        """CAS-apply one authorized lifecycle step so concurrent releases cannot overwrite state."""
        target = transition_model_status(actor, expected, target)
        with self.repository.database.transaction(write=True) as connection:
            if target is ModelStatus.RELEASED:
                row = connection.execute(
                    "SELECT m.status,m.weights_sha256,r.dataset_id,r.parameters_json,r.metrics_json "
                    "FROM model_versions m JOIN training_runs r ON r.id=m.run_id WHERE m.id=?",
                    (model_id,),
                ).fetchone()
                if row is None or row["status"] != expected.value:
                    raise ValueError(
                        "Der Modellstatus wurde inzwischen geändert. Bitte neu laden."
                    )
                threshold = TrainingParameters(
                    **json.loads(row["parameters_json"])
                ).evaluation_threshold
                metrics = json.loads(row["metrics_json"])
                test = metrics.get("image_test")
                if not isinstance(test, dict) or test.get("threshold") != threshold:
                    raise ValueError(
                        "Freigabe benötigt unabhängige Testergebnisse am ausgewerteten Threshold."
                    )
                confusion = test.get("confusion", {})
                if not isinstance(confusion, dict):
                    raise ValueError("Ungültige bildbasierte Testauswertung.")
                counts = [
                    confusion.get(name)
                    for name in (
                        "true_good_predicted_good",
                        "true_good_predicted_bad",
                        "true_bad_predicted_good",
                        "true_bad_predicted_bad",
                    )
                ]
                if (
                    not all(type(value) is int and value >= 0 for value in counts)
                    or type(test.get("count")) is not int
                    or sum(counts) != test["count"]
                    or sum(counts[:2]) == 0
                    or sum(counts[2:]) == 0
                ):
                    raise ValueError(
                        "Freigabe benötigt geprüfte Gut- und Ausschussbilder im unabhängigen Test."
                    )
                evidence = {
                    "snapshot": row["dataset_id"],
                    "weights_sha256": row["weights_sha256"],
                    "evaluation_threshold": threshold,
                    "image_val": metrics.get("image_val"),
                    "image_test": metrics.get("image_test"),
                }
                connection.execute(
                    "INSERT INTO model_release_reviews VALUES (?,?,?,?,?)",
                    (
                        model_id,
                        threshold,
                        actor.subject,
                        now(),
                        json.dumps(evidence, allow_nan=False),
                    ),
                )
            result = connection.execute(
                "UPDATE model_versions SET status=? WHERE id=? AND status=?",
                (target.value, model_id, expected.value),
            )
            if result.rowcount != 1:
                raise ValueError(
                    "Der Modellstatus wurde inzwischen geändert. Bitte neu laden."
                )
