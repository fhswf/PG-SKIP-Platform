"""Authorization for identities verified by the authentication boundary.

This module does not validate tokens. The caller may set authenticated=True
only after verifying the identity with the configured authentication provider.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from vision_workbench.core.domain import ModelStatus


class Role(StrEnum):
    """Roles derived from verified groups, shared by UI navigation and services."""

    DEVELOPER = "developer"
    USER = "user"


@dataclass(frozen=True)
class Principal:
    """Immutable authenticated identity passed explicitly across service boundaries."""

    subject: str
    role: Role

    def __post_init__(self) -> None:
        if not isinstance(self.subject, str) or not self.subject.strip():
            raise ValueError("An authenticated subject must be a nonempty string")
        object.__setattr__(self, "role", Role(self.role))


def principal_from_claims(
    claims: Mapping, *, authenticated: bool, require_app_role: bool = False
) -> Principal:
    """Use exact group names; missing or malformed groups grant no privileges."""
    if authenticated is not True:
        raise PermissionError("An authenticated identity is required")
    if not isinstance(claims, Mapping):
        raise PermissionError("Authenticated identity claims are required")
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise PermissionError("An authenticated subject is required")
    if require_app_role:
        roles = claims.get("roles")
        if not isinstance(roles, (list, tuple)) or not all(
            isinstance(role, str) for role in roles
        ):
            raise PermissionError("Keine gültige Vision-App-Rolle vorhanden.")
        if "developer" in roles:
            return Principal(subject, Role.DEVELOPER)
        if "user" in roles:
            return Principal(subject, Role.USER)
        raise PermissionError("Keine Freigabe für diese Vision-App vorhanden.")
    groups = claims.get("groups")
    valid_groups = isinstance(groups, (list, tuple)) and all(
        isinstance(group, str) and bool(group.strip()) for group in groups
    )
    developer = valid_groups and bool(
        {"skip-admins", "vision-developers"}.intersection(groups)
    )
    return Principal(subject, Role.DEVELOPER if developer else Role.USER)


def require_developer(principal: Principal) -> None:
    """Guard dataset edits, training controls and model lifecycle operations."""
    if not isinstance(principal, Principal) or principal.role is not Role.DEVELOPER:
        raise PermissionError("Developer access is required")


def visible_model_statuses(principal: Principal) -> frozenset[ModelStatus]:
    """Return the authoritative usable model statuses for an authenticated actor."""
    if not isinstance(principal, Principal):
        raise PermissionError("An authenticated principal is required")
    if principal.role is Role.DEVELOPER:
        return frozenset((ModelStatus.DRAFT, ModelStatus.TESTED, ModelStatus.RELEASED))
    return frozenset((ModelStatus.RELEASED,))


def transition_model_status(
    principal: Principal, current: ModelStatus, target: ModelStatus
) -> ModelStatus:
    """Allow developers to advance exactly one step through the lifecycle."""
    require_developer(principal)
    current, target = ModelStatus(current), ModelStatus(target)
    next_status = {
        ModelStatus.DRAFT: ModelStatus.TESTED,
        ModelStatus.TESTED: ModelStatus.RELEASED,
        ModelStatus.RELEASED: ModelStatus.ARCHIVED,
    }
    if next_status.get(current) is not target:
        raise ValueError(f"Invalid model status transition: {current} -> {target}")
    return target
