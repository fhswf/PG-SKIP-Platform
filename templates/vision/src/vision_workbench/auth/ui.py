"""Authenticate via native OIDC or the existing Authentik outpost."""

import logging
from html import escape

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from vision_workbench.auth.forward_auth import (
    ForwardAuthConfig,
    ForwardAuthDenied,
    verify_session,
)
from vision_workbench.auth.oidc import verified_principal
from vision_workbench.core.access import Principal, Role
from vision_workbench.core.config import AuthenticationMode, Settings


def _clear_identity() -> None:
    prepared = st.session_state.pop("import_preview", None)
    if prepared is not None:
        prepared.close()
    st.session_state.clear()


def _forward_actor(settings: Settings) -> Principal:
    config = ForwardAuthConfig.from_env(settings)
    try:
        identity = verify_session(config, st.context.headers)
    except ForwardAuthDenied as exc:
        _clear_identity()
        st.error(str(exc))
        st.link_button("Über Authentik erneut öffnen", config.app_url)
        st.stop()
    old_actor = st.session_state.get("_verified_actor")
    if old_actor is not None and old_actor != identity.principal:
        _clear_identity()
        st.warning("Anmeldung oder Berechtigungen geändert. Bitte die App neu öffnen.")
        st.link_button("App neu öffnen", config.app_url)
        st.stop()
    st.session_state["_verified_actor"] = identity.principal
    st.session_state["_verified_name"] = identity.display_name
    return identity.principal


def recheck_actor(actor: Principal) -> Principal:
    """Callbacks and fragment reruns must not reuse previous authorization."""
    settings = Settings.from_env()
    if settings.auth_mode is AuthenticationMode.FORWARDAUTH:
        current = _forward_actor(settings)
        if current != actor:
            _clear_identity()
            st.error("Die Berechtigung hat sich geändert. Bitte die App neu öffnen.")
            st.stop()
        return current
    if settings.auth_mode is AuthenticationMode.OIDC:
        current = _oidc_actor()
        if current != actor:
            _clear_identity()
            st.error("Die Berechtigung hat sich geändert. Bitte die App neu öffnen.")
            st.stop()
        return current
    return Principal("demo", Role.DEVELOPER)


def _oidc_actor() -> Principal:
    claims = st.user.to_dict()
    try:
        actor = st.session_state.get("_verified_actor")
        current = verified_principal(
            claims,
            st.user.tokens.get("access", ""),
            st.secrets["auth"]["server_metadata_url"],
        )
        if actor is not None and actor != current:
            _clear_identity()
            st.warning(
                "Anmeldung oder Berechtigungen geändert. Bitte die App neu öffnen."
            )
            st.stop()
        st.session_state["_verified_actor"] = current
        return current
    except (PermissionError, ValueError, KeyError) as exc:
        logging.getLogger(__name__).warning("OIDC access denied: %s", exc)
        logging.getLogger(__name__).debug("OIDC claim keys: %s", sorted(claims))
        _clear_identity()
        st.error(
            "Anmeldung abgelaufen oder keine aktuelle Freigabe für diese Vision-App vorhanden."
        )
        if st.button("Erneut bei Authentik anmelden"):
            st.logout()
        st.stop()


def authenticated_actor(settings: Settings) -> Principal:
    """Authenticate before rendering projects or models; clear session data on logout."""
    if settings.auth_mode is AuthenticationMode.DEMO:
        st.warning(
            "Demomodus: keine Anmeldung und keine Zugriffsbeschränkung. "
            "Alle Besucher können Daten bearbeiten, trainieren und Modelle freigeben."
        )
        st.sidebar.caption("Demomodus · Admin (alle App-Rechte)")
        return Principal("demo", Role.DEVELOPER)
    if settings.auth_mode is AuthenticationMode.FORWARDAUTH:
        actor = _forward_actor(settings)
        config = ForwardAuthConfig.from_env(settings)
        st.sidebar.caption("Entwickler" if actor.role is Role.DEVELOPER else "Anwender")
        if st.sidebar.button("Abmelden"):
            _clear_identity()
            st.info("Die Abmeldung bei Authentik abschließen:")
            st.link_button("Bei Authentik abmelden", config.logout_url)
            st.stop()
        return actor
    try:
        configured = "auth" in st.secrets
    except StreamlitSecretNotFoundError:
        configured = False
    if not configured:
        st.error(
            "Die Anmeldung ist nicht eingerichtet. Bitte den Betreiber kontaktieren."
        )
        st.stop()
    if not st.user.is_logged_in:
        st.login()
        st.stop()
    actor = _oidc_actor()
    st.sidebar.caption("Entwickler" if actor.role is Role.DEVELOPER else "Anwender")
    if st.sidebar.button("Abmelden"):
        prepared = st.session_state.pop("import_preview", None)
        if prepared is not None:
            prepared.close()
        st.session_state.clear()
        st.logout()
    return actor


def identity_badge(actor: Principal, settings: Settings) -> None:
    """Show the verified display name, never raw HTML from identity claims."""
    if settings.auth_mode is AuthenticationMode.DEMO:
        name = "Demo"
    elif settings.auth_mode is AuthenticationMode.FORWARDAUTH:
        name = st.session_state.get("_verified_name", "Angemeldet")
    else:
        claims = st.user.to_dict()
        name = next(
            (
                value.strip()
                for key in ("name", "preferred_username", "given_name")
                if isinstance(value := claims.get(key), str) and value.strip()
            ),
            "Angemeldet",
        )
    role = (
        "Admin (Demo)"
        if settings.auth_mode is AuthenticationMode.DEMO
        else "Entwickler" if actor.role is Role.DEVELOPER else "Anwender"
    )
    st.html(
        '<div aria-label="Angemeldeter Benutzer" style="text-align:right;padding-top:1rem;overflow-wrap:anywhere">'
        f'<div style="font-weight:600">{escape(name[:200])}</div>'
        f'<div style="font-size:0.8rem;opacity:0.7">{role}</div></div>'
    )
