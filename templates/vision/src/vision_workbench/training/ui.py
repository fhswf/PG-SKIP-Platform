"""Training controls, persistent run comparison and developer model lifecycle."""

import json
from dataclasses import asdict
from datetime import datetime

import streamlit as st

from vision_workbench.auth.ui import recheck_actor
from vision_workbench.core.access import Principal
from vision_workbench.core.domain import ModelStatus
from vision_workbench.datasets.snapshots import DatasetVersion
from vision_workbench.ml.parameters import TrainingParameters
from vision_workbench.storage.repository import Repository
from vision_workbench.training.curves_ui import training_curves
from vision_workbench.training.service import TrainingService

_STATUS = {
    "queued": "Wartend",
    "running": "Training läuft",
    "cancelling": "Wird abgebrochen",
    "cancelled": "Abgebrochen",
    "failed": "Fehlgeschlagen",
    "succeeded": "Abgeschlossen",
}


def _duration(started: str | None, ended: str | None) -> str:
    if not started or not ended:
        return "–"
    return f"{(datetime.fromisoformat(ended) - datetime.fromisoformat(started)).total_seconds():.1f} s"


def training_controls(
    repository: Repository,
    project_id: str,
    actor: Principal,
    version: DatasetVersion | None,
) -> None:
    """Show worker hardware, validate run parameters and offer queue/lifecycle controls."""
    st.subheader("Training starten")
    try:
        hardware = json.loads(
            (repository.database.path.parent / "runtime.json").read_text(
                encoding="utf-8"
            )
        )
    except (OSError, ValueError):
        st.caption(
            "Der Worker ermittelt das verfügbare Trainingsgerät. Der Standardcontainer verwendet CPU."
        )
    else:
        if "error" in hardware:
            st.error(hardware["error"])
            return
        st.caption(
            f"Trainingsgerät: {hardware['name']} ({hardware['device']}) · PyTorch {hardware['torch']}"
        )
    st.caption(
        "Ein Trainingslauf gleichzeitig; weitere Läufe warten. Vorhandene Datensatz-Versionen bleiben unverändert."
    )
    service = TrainingService(repository)
    expert = st.checkbox("Expertenmodus", key=f"expert_{project_id}")
    with st.form(f"training_parameters_{project_id}"):
        size = st.selectbox(
            "Modellgröße",
            ["nano", "small", "medium", "large"],
            format_func=lambda value: value.title(),
        )
        if expert:
            left, middle, right = st.columns(3)
            epochs = left.number_input(
                "Epochs", min_value=1, max_value=1000, value=30, step=1
            )
            image_size = middle.selectbox(
                "Bildgröße", [64, 96, 128, 320, 480, 640, 960, 1280, 1536], index=5
            )
            batch_mode = right.selectbox(
                "Batchgröße", ["Auto", "1", "2", "4", "8", "16", "32", "64"], index=2
            )
            learning_rate = left.number_input(
                "Learning Rate",
                min_value=0.000001,
                max_value=0.1,
                value=0.001,
                format="%.6f",
            )
            patience = middle.number_input(
                "Patience", min_value=0, max_value=1000, value=10, step=1
            )
        st.caption(
            "Ohne Expertenmodus gelten 30 Epochs, 640 Pixel, Batch 2, Learning Rate 0,001 und Patience 10. Auto-Batch nutzt auf CPU Batch 4. Kleine Bildgrößen eignen sich für Funktionsprüfungen."
        )
        st.caption(
            "Ausgewählter Datensatz: "
            + (
                version.id[:12]
                if version
                else "Bitte zuerst eine Datensatz-Version erstellen."
            )
        )
        start = st.form_submit_button(
            "Training in Warteschlange aufnehmen",
            disabled=version is None,
            type="primary",
        )
    if start:
        try:
            parameters = (
                TrainingParameters(
                    size=size,
                    epochs=int(epochs),
                    image_size=int(image_size),
                    batch_size=-1 if batch_mode == "Auto" else int(batch_mode),
                    learning_rate=learning_rate,
                    patience=int(patience),
                )
                if expert
                else TrainingParameters(size=size, batch_size=2)
            )
            run = service.enqueue(version.id, parameters, actor=actor)
        except (ValueError, KeyError) as exc:
            st.error(str(exc))
        else:
            st.success(f"Trainingslauf {run.id[:12]} wartet auf den Worker.")
    _run_monitor(service, project_id, actor)
    _model_status(service, project_id, actor)


@st.fragment(run_every=2)
def _run_monitor(service: TrainingService, project_id: str, actor: Principal) -> None:
    """Refresh persisted progress and bounded logs without executing training in Streamlit."""
    actor = recheck_actor(actor)
    runs = service.list_runs(project_id, actor=actor)
    st.subheader("Trainingsläufe vergleichen")
    if not runs:
        st.caption("Noch keine Trainingsläufe.")
        return
    rows = []
    for run in runs:
        metrics = run.metrics.get("validation", {})
        rows.append(
            {
                "Lauf": run.id[:12],
                "Status": _STATUS[run.status],
                "Datensatz": run.dataset_id[:12],
                "Basismodell": run.parameters.base_model,
                "Gerät": run.device or "–",
                "Dauer": _duration(run.started_at, run.ended_at),
                "Precision": metrics.get("metrics/precision(B)"),
                "Recall": metrics.get("metrics/recall(B)"),
                "mAP50": metrics.get("metrics/mAP50(B)"),
                "mAP50-95": metrics.get("metrics/mAP50-95(B)"),
            }
        )
    st.dataframe(rows, hide_index=True, width="stretch")
    indexed = {run.id: run for run in runs}
    selected = st.selectbox(
        "Trainingslauf",
        list(indexed),
        format_func=lambda identifier: (
            f"{identifier[:12]} · {_STATUS[indexed[identifier].status]}"
        ),
        key=f"run_selection_{project_id}",
    )
    run = indexed[selected]
    st.caption(
        f"Erstellt: {run.created_at} · Start: {run.started_at or '–'} · Ende: {run.ended_at or '–'}"
    )
    if run.error:
        st.error(run.error)
    if run.status in {"queued", "running"} and st.button(
        "Trainingslauf abbrechen", key=f"cancel_{run.id}"
    ):
        service.cancel(run.id, actor=actor)
        st.rerun(scope="fragment")
    if run.status in {"failed", "cancelled"} and st.button(
        "Trainingslauf wiederholen", key=f"retry_{run.id}"
    ):
        retry = service.retry(run.id, actor=actor)
        st.success(f"Neuer Lauf {retry.id[:12]} eingereiht.")
    if "epoch" in run.metrics:
        st.progress(
            min(1.0, run.metrics["epoch"] / run.metrics["epochs"]),
            text=f"Epoche {run.metrics['epoch']} / {run.metrics['epochs']}",
        )
    with st.expander("Parameter und Metriken"):
        st.json(asdict(run.parameters))
        if run.metrics:
            st.json(run.metrics)
    for split, label in (("val", "Validation"), ("test", "Test")):
        metric = run.metrics.get(f"image_{split}")
        if metric:
            st.markdown(f"**Bildbasierte Confusion Matrix · {label}**")
            confusion = metric["confusion"]
            st.dataframe(
                [
                    {
                        "Tatsächlich": "Fehlerfrei",
                        "Vorhersage Fehlerfrei": confusion["true_good_predicted_good"],
                        "Vorhersage Ausschuss": confusion["true_good_predicted_bad"],
                    },
                    {
                        "Tatsächlich": "Ausschuss",
                        "Vorhersage Fehlerfrei": confusion["true_bad_predicted_good"],
                        "Vorhersage Ausschuss": confusion["true_bad_predicted_bad"],
                    },
                ],
                hide_index=True,
            )
            st.caption(
                f"{metric['count']} Bilder · Threshold {metric['threshold']} · Accuracy {metric['accuracy']:.3f}"
            )
    with st.expander("Laufprotokoll", expanded=True):
        curves_tab, log_tab = st.tabs(["Trainingskurven", "Textprotokoll"])
        work_dir = service.repository.database.path.parent / "runs" / run.id
        with curves_tab:
            training_curves(work_dir, run.metrics)
        with log_tab:
            path = work_dir / "training.log"
            try:
                with path.open("rb") as log:
                    log.seek(max(0, path.stat().st_size - 64 * 1024))
                    text = log.read(64 * 1024).decode("utf-8", errors="replace")
            except OSError:
                st.caption("Noch kein Laufprotokoll vorhanden.")
            else:
                st.code(text, language=None)


@st.fragment(run_every=3)
def _model_status(service: TrainingService, project_id: str, actor: Principal) -> None:
    """Offer only the next human-reviewed lifecycle step; the service enforces authorization."""
    actor = recheck_actor(actor)
    st.subheader("Modellversionen")
    models = [
        model
        for model in service.list_models(actor=actor, include_archived=True)
        if model.project_id == project_id
    ]
    if not models:
        st.caption(
            "Nach einem erfolgreichen Training erscheint hier eine Modellversion als Entwurf."
        )
        return
    selected = st.selectbox(
        "Modellversion",
        models,
        format_func=lambda model: (
            f"{model.id[:12]} · {model.status.display_name} · Lauf {model.run_id[:12]}"
        ),
    )
    next_status = {
        ModelStatus.DRAFT: ModelStatus.TESTED,
        ModelStatus.TESTED: ModelStatus.RELEASED,
        ModelStatus.RELEASED: ModelStatus.ARCHIVED,
    }.get(selected.status)
    st.caption(f"Gewichte SHA-256: {selected.weights_sha256}")
    if selected.status is not ModelStatus.ARCHIVED:
        threshold = service.operating_threshold(selected.id, actor=actor)
        st.caption(
            f"Ausgewerteter und bei Freigabe festgeschriebener Threshold: {threshold:g}"
        )
    review = service.release_review(selected.id, actor=actor)
    if review:
        with st.expander("Dokumentierte Modellfreigabe"):
            st.json(review)
    if next_status is ModelStatus.RELEASED:
        st.info(
            "Die Freigabe bindet dieses Modell an den beim Training ausgewerteten Threshold. "
            "Anwender können ihn nicht verändern. Die Freigabe benötigt unabhängige Testbilder beider Klassen am gleichen Threshold. Prüfe insbesondere "
            "durchgelassene Defekte und unabhängige Testergebnisse; Trainingserfolg allein genügt nicht."
        )
    from vision_workbench.platform_storage.ui import export_controls

    export_controls(service.repository, actor, "model", selected.id)
    if next_status is not None:
        checked = st.checkbox(
            "Ich habe die Ergebnisse geprüft und bestätige diesen Statuswechsel.",
            key=f"model_confirm_{selected.id}_{selected.status}",
        )
        if st.button(f"Als {next_status.display_name} markieren", disabled=not checked):
            try:
                service.set_model_status(
                    selected.id, selected.status, next_status, actor=actor
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.rerun()
