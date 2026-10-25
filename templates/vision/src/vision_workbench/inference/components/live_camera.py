"""Streamlit adapter for the browser's bounded continuous camera protocol.

Live frames remain transient. A developer may freeze one separate raw photo,
label it in memory and explicitly approve its import into a selected project.
"""

import re
from base64 import b64decode
from dataclasses import asdict
from importlib.resources import files
from time import monotonic

import streamlit as st

from vision_workbench.auth.ui import recheck_actor
from vision_workbench.core.access import Principal, Role
from vision_workbench.datasets.capture import (
    MAX_PHOTO_BYTES,
    MAX_PHOTO_EDGE,
    parse_photo,
)
from vision_workbench.inference.live_service import (
    MAX_FPS,
    MAX_FRAME_BYTES,
    MAX_FRAME_EDGE,
    infer_frame,
)
from vision_workbench.inference.model_loader import ModelRuntime, RuntimeBusyError
from vision_workbench.labeling.capture_ui import discard_photo, photo_review
from vision_workbench.ml.device import DeviceUnavailableError
from vision_workbench.storage.repository import Repository

_COMPONENT = st.components.v2.component(
    "vision_live_camera",
    html="""<div class="controls"><button class="start">Kamera starten</button>
    <button class="pause" disabled>Pause / Foto aufnehmen</button>
    <button class="resume" disabled>Fortsetzen</button>
    <button class="stop" disabled>Kamera stoppen</button></div>
    <p class="status" role="status" aria-live="polite">Kamera ist gestoppt.</p>
    <div class="views"><figure><figcaption>Live-Bild</figcaption><video autoplay playsinline muted></video></figure>
    <figure><figcaption>Zuletzt geprüftes Bild</figcaption><canvas class="result"></canvas></figure></div>
    <p class="decision" aria-live="polite"></p><small class="metrics"></small>""",
    css="""button{padding:8px 14px;margin-right:8px;border:1px solid #8390a3;border-radius:6px;
    background:var(--st-background-color);color:var(--st-text-color);cursor:pointer}
    button:disabled{opacity:.5;cursor:default}.views{display:flex;flex-wrap:wrap;gap:12px}
    figure{flex:1;min-width:220px;margin:0}video,canvas{width:100%;max-height:480px;object-fit:contain;background:#171b22}
    figcaption,small{font-size:13px}.decision{font-weight:600}""",
    js=files("vision_workbench.inference.components")
    .joinpath("live_camera.js")
    .read_text(encoding="utf-8"),
)


@st.cache_resource(max_entries=1, show_spinner=False)
def _runtime(database_path: str) -> ModelRuntime:
    from vision_workbench.storage.database import Database

    return ModelRuntime(Repository(Database(database_path)))


@st.fragment
def camera_controls(
    repository: Repository,
    actor: Principal,
    model_id: str | None = None,
    threshold: float = 0.25,
    *,
    capture_project: str | None = None,
) -> None:
    """Mount a model-backed live stream or model-free developer photo capture."""
    actor = recheck_actor(actor)
    runtime = _runtime(str(repository.database.path)) if model_id is not None else None
    if actor.role is Role.DEVELOPER and capture_project is None:
        projects = repository.list_projects(actor=actor)
        if projects:
            names = {project.id: project.name for project in projects}

            def project_changed() -> None:
                discard_photo()
                st.session_state["live_generation"] = (
                    st.session_state.get("live_generation", 0) + 1
                )

            capture_project = st.selectbox(
                "Zielprojekt für Kameraaufnahmen",
                list(names),
                format_func=names.get,
                key="capture_project",
                on_change=project_changed,
            )
        else:
            st.info("Für Fotoaufnahmen zuerst unter Datensatz ein Projekt anlegen.")
    capture_enabled = actor.role is Role.DEVELOPER and capture_project is not None
    generation = st.session_state.get("live_generation", 0)
    key = f"live_camera_{generation}_{model_id}_{threshold}_{actor.subject}"
    st.caption(
        "Kamera ausdrücklich starten und stoppen. Live-Bilder werden flüchtig verarbeitet. "
        + (
            "Maximal 4 Prüfungen/s und 640 Pixel Kantenlänge; langsame Prüfungen überspringen alte Frames."
            if model_id is not None
            else "Fotoaufnahme ohne Modell; vor der Übernahme selbst klassifizieren und labeln."
        )
    )

    if capture_enabled:
        st.caption(
            "Pause / Foto aufnehmen friert das aktuelle Kamerabild ein. Erst nach Labelprüfung und Bestätigung wird es im Zielprojekt gespeichert. Fortsetzen verwirft den Entwurf."
        )

    def stopped() -> None:
        if runtime is not None:
            runtime.clear()
        discard_photo()
        st.session_state.pop("live_ack", None)
        st.session_state.pop("live_last_frame", None)

    def frame_received() -> None:
        event = st.session_state.get(key, {}).get("frame")
        acknowledgement = {
            "fatal": "Ungültige Kameranachricht. Bitte die Kamera neu starten."
        }
        try:
            if (
                not isinstance(event, dict)
                or set(event) != {"stream", "sequence", "jpeg"}
                or not isinstance(event["stream"], str)
                or re.fullmatch(r"[a-zA-Z0-9-]{1,64}", event["stream"]) is None
                or type(event["sequence"]) is not int
                or not 1 <= event["sequence"] < 2**53
                or not isinstance(event["jpeg"], str)
                or len(event["jpeg"]) > ((MAX_FRAME_BYTES + 2) // 3) * 4
            ):
                raise ValueError
            acknowledgement = {"stream": event["stream"], "sequence": event["sequence"]}
            now = monotonic()
            if (
                now - st.session_state.get("live_last_frame", -float("inf"))
                < 1 / MAX_FPS
            ):
                acknowledgement["busy"] = True
            else:
                st.session_state["live_last_frame"] = now
                raw = b64decode(event["jpeg"], validate=True)
                current_actor = recheck_actor(actor)
                if runtime is None or model_id is None:
                    return
                result = infer_frame(
                    runtime, model_id, raw, threshold, actor=current_actor
                )
                acknowledgement.update(
                    label=result.prediction.label.display_name,
                    score=result.prediction.defect_score,
                    boxes=[
                        {"box": asdict(item.box), "score": item.score}
                        for item in result.prediction.detections
                    ],
                    latency_ms=result.latency_ms,
                    device=result.hardware["device"],
                    name=result.hardware["name"],
                )
        except RuntimeBusyError:
            acknowledgement["busy"] = True
        except DeviceUnavailableError as exc:
            acknowledgement["fatal"] = str(exc)
        except PermissionError:
            acknowledgement["fatal"] = (
                "Das Modell ist nicht mehr für dein Konto verfügbar. Bitte ein anderes Modell wählen."
            )
        except Exception:
            # Decoder/YOLO exceptions may include paths or input representations.
            # Never persist them or turn a failed frame into a good decision.
            acknowledgement["fatal"] = (
                "Die Live-Prüfung ist fehlgeschlagen. Kamerabild, Modellgewichte und verfügbare Ressourcen prüfen."
            )
        st.session_state["live_ack"] = acknowledgement

    def photo_received() -> None:
        try:
            if not capture_enabled:
                raise PermissionError(
                    "Fotoaufnahmen benötigen Entwicklerrechte und ein Zielprojekt."
                )
            photo = parse_photo(
                st.session_state.get(key, {}).get("photo"), actor=recheck_actor(actor)
            )
        except (ValueError, PermissionError):
            st.session_state["camera_error"] = (
                "Die Aufnahme konnte nicht übernommen werden. Berechtigung, JPEG und Größenlimits prüfen."
            )
        else:
            st.session_state.pop("camera_notice", None)
            st.session_state.pop("camera_error", None)
            st.session_state["camera_photo"] = photo
            st.session_state["camera_boxes"] = ()
            st.session_state["camera_revision"] = 0
            st.session_state.pop("live_resume", None)

    def resumed() -> None:
        photo = st.session_state.get("camera_photo")
        if (
            photo is not None
            and st.session_state.get(key, {}).get("resumed") == photo.id
        ):
            discard_photo()

    _COMPONENT(
        data={
            "model": model_id,
            "capture_enabled": capture_enabled,
            "photo_edge": MAX_PHOTO_EDGE,
            "photo_bytes": MAX_PHOTO_BYTES,
            "resume": st.session_state.get("live_resume"),
            "threshold": threshold,
            "max_edge": MAX_FRAME_EDGE,
            "max_bytes": MAX_FRAME_BYTES,
            "interval_ms": 1000 / MAX_FPS,
            "ack": st.session_state.get("live_ack"),
        },
        key=key,
        on_frame_change=frame_received,
        on_stopped_change=stopped,
        on_photo_change=photo_received,
        on_resumed_change=resumed,
    )

    if capture_enabled:
        photo_review(repository, actor, capture_project)
