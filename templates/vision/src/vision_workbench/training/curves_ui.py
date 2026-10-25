"""Interactive epoch charts with explicit axes and comparable loss components."""

from pathlib import Path

from vision_workbench.training.curves import (
    LOSSES,
    MAP,
    PRECISION_RECALL_F1,
    epoch_history,
)


def _chart_spec(history, keys, *, percentage=False):
    """Keep gaps between measurements; each metric segment has its own line."""
    values = []
    for key, label in keys.items():
        segment = 0
        for row in history:
            value = row.get(key)
            if value is None:
                segment += 1
                continue
            values.append(
                {
                    "Epoche": row["epoch"],
                    "Kennzahl": label,
                    "Wert": value,
                    "Segment": f"{key}-{segment}",
                }
            )
    if not values:
        return None
    labels = [
        label for label in keys.values() if any(v["Kennzahl"] == label for v in values)
    ]
    palette = ["#2563eb", "#16a34a", "#7c3aed"]
    colors = [palette[list(keys.values()).index(label)] for label in labels]
    last_epoch = history[-1]["epoch"]
    scale = (
        {"domain": [0, 1], "nice": False}
        if percentage
        else {"zero": True, "domainMin": 0}
    )
    return {
        "data": {"values": values},
        "height": 260,
        "mark": {"type": "line", "point": {"filled": True, "size": 24}},
        "encoding": {
            "x": {
                "field": "Epoche",
                "type": "quantitative",
                "scale": {"domain": [1, max(2, last_epoch)], "nice": False},
                "axis": {
                    "title": "Abgeschlossene Epoche",
                    "format": "d",
                    "tickMinStep": 1,
                    "tickCount": min(12, max(2, last_epoch)),
                },
            },
            "y": {
                "field": "Wert",
                "type": "quantitative",
                "scale": scale,
                "axis": {
                    "title": "Anteil (%)" if percentage else "Verlust",
                    "format": ".0%" if percentage else ".3~g",
                },
            },
            "color": {
                "field": "Kennzahl",
                "type": "nominal",
                "scale": {
                    "domain": labels,
                    "range": colors,
                },
                "legend": {"title": None, "orient": "bottom"},
            },
            "detail": {"field": "Segment", "type": "nominal"},
            "order": {"field": "Epoche", "type": "quantitative"},
            "tooltip": [
                {"field": "Epoche", "type": "quantitative", "format": "d"},
                {"field": "Kennzahl", "type": "nominal"},
                {
                    "field": "Wert",
                    "type": "quantitative",
                    "format": ".1%" if percentage else ".5~g",
                },
            ],
        },
    }


def training_curves(work_dir: Path, metrics: dict):
    """Render validation quality on 0–100% axes and one scale per loss component."""
    import streamlit as st

    history = epoch_history(work_dir, metrics)
    if not history:
        st.info(
            "Kurven erscheinen nach der ersten abgeschlossenen Epoche mit Messwerten."
        )
        return
    st.caption(
        f"Stand: Epoche {history[-1]['epoch']} · Aktualisierung alle 2 Sekunden; neue Messpunkte nach abgeschlossenen Epochen."
    )
    for title, keys in (
        ("Precision, Recall und F1-Score", PRECISION_RECALL_F1),
        ("mAP: Genauigkeit der Fehlerboxen", MAP),
    ):
        spec = _chart_spec(history, keys, percentage=True)
        if spec is not None:
            st.markdown(f"**{title}**")
            st.vega_lite_chart(spec=spec, width="stretch")
    last = history[-1]
    quality = {**PRECISION_RECALL_F1, **MAP}
    if any(key in last for key in quality):
        for column, (key, label) in zip(st.columns(5), quality.items()):
            value = last.get(key)
            column.metric(label, f"{value:.1%}" if value is not None else "–")
    st.caption(
        "Precision: Anteil richtiger Defektmeldungen. Recall: Anteil gefundener annotierter Defekte. "
        "F1 = 2 × Precision × Recall / (Precision + Recall); ein hoher Wert benötigt beides. "
        "F1 wird pro Epoche aus den vorhandenen Boxmetriken berechnet; fehlt ein Wert, bleibt eine Lücke. "
        "mAP@50 und mAP@50–95 bewerten zusätzlich die Genauigkeit der Fehlerboxen. "
        "Alle Qualitätskurven haben dieselbe feste Skala von 0 bis 100 %. "
        "Die Gut-/Ausschussentscheidung des ganzen Bildes und ihr gewählter Threshold werden separat bewertet."
    )
    st.markdown("**Trainings- und Validierungsverluste**")
    specs = []
    for loss, title in zip(LOSSES, ("Box-Loss", "Klassen-Loss", "L1-Loss", "DFL-Loss")):
        spec = _chart_spec(
            history, {f"train/{loss}": "Training", f"val/{loss}": "Validierung"}
        )
        if spec is not None:
            specs.append((title, spec))
    if specs:
        for tab, (_, spec) in zip(st.tabs([title for title, _ in specs]), specs):
            with tab:
                st.vega_lite_chart(spec=spec, width="stretch")
    else:
        st.caption("Noch keine Verlustwerte vorhanden.")
    st.caption(
        "Jeder Verlusttyp hat eine eigene lineare Skala ab null; Training und Validierung teilen sich diese Skala. "
        "So bleiben auch kleine L1-Verluste sichtbar. Werte verschiedener Verlusttypen sind nicht direkt vergleichbar. "
        "Verluste sollten tendenziell sinken. Gegenläufige Trainings- und Validierungsverluste können auf Überanpassung hinweisen."
    )
