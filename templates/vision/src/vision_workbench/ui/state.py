"""Reset transient UI state without loading inference or camera components."""

import streamlit as st


def clear_camera() -> None:
    """Invalidate acknowledgements when navigation, identity or settings change."""
    for key in (
        "camera_photo",
        "camera_boxes",
        "camera_revision",
        "camera_notice",
        "camera_error",
        "live_resume",
    ):
        st.session_state.pop(key, None)
    st.session_state.pop("live_ack", None)
    st.session_state.pop("live_last_frame", None)
    st.session_state["live_generation"] = st.session_state.get("live_generation", 0) + 1


def clear_results() -> None:
    """Drop session downloads and invalidate live acknowledgements after input changes."""
    st.session_state.pop("inference_result", None)
    clear_camera()


def clear_preview() -> None:
    clear_results()
    preview = st.session_state.pop("import_preview", None)
    if preview is not None:
        preview.close()
    st.session_state.pop("confirm_imported_labels", None)
