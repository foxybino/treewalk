"""Proxy Auth forward-auth header parsing and permission enforcement.

Integrates directly with the homelab nginx + rbac forward-auth stack:
  - X-Auth-Email (or X-Auth-Request-Email / X-Forwarded-Email / Remote-Email)
  - X-Auth-Roles (or X-Auth-Request-Roles / X-Forwarded-Groups / Remote-Groups)
  - X-Auth-User  (or X-Auth-Request-User / X-Auth-Request-Preferred-Username)

Proxy Auth emits comma-separated roles such as:
  - "founder,admin"  -> admin (full read, edit, create, delete, import, export)
  - "admin"          -> admin (full read, edit, create, delete, import, export)
  - "editor"         -> editor (read, edit, create, export)
  - "member"         -> viewer by default, or editor if TREEWALK_MEMBER_CAN_EDIT=true
  - "viewer"         -> viewer (read, search, export)
"""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status

from .config import Settings, get_settings


@dataclass(frozen=True)
class AuthUser:
    email: str
    display_name: str
    roles: tuple[str, ...]
    can_view: bool
    can_edit: bool
    can_admin: bool
    auth_mode: str

    @property
    def primary_role(self) -> str:
        if "founder" in self.roles:
            return "founder"
        if self.can_admin:
            return "admin"
        if self.can_edit:
            return "editor"
        return "viewer"


def _first_header(request: Request, names: tuple[str, ...]) -> str:
    for name in names:
        value = request.headers.get(name, "").strip()
        if value:
            return value
    return ""


def parse_roles(raw: str) -> tuple[str, ...]:
    parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
    return tuple(dict.fromkeys(parts))


def resolve_user(request: Request, settings: Settings) -> AuthUser:
    if settings.auth_mode == "dev":
        email = _first_header(
            request, ("x-auth-email", "x-auth-request-email")
        ) or settings.dev_email
        raw_roles = _first_header(
            request, ("x-auth-roles", "x-auth-request-roles")
        ) or settings.dev_roles
        display = _first_header(
            request, ("x-auth-user", "x-auth-request-preferred-username")
        ) or email.split("@")[0]
    else:
        email = _first_header(
            request,
            (
                "x-auth-email",
                "x-auth-request-email",
                "x-forwarded-email",
                "remote-email",
            ),
        )
        raw_roles = _first_header(
            request,
            (
                "x-auth-roles",
                "x-auth-request-roles",
                "x-forwarded-groups",
                "remote-groups",
            ),
        )
        display = (
            _first_header(
                request,
                (
                    "x-auth-user",
                    "x-auth-request-preferred-username",
                    "x-auth-request-user",
                    "remote-user",
                ),
            )
            or (email.split("@")[0] if email else "")
        )

    if not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required (missing proxy auth identity header).",
        )

    roles = parse_roles(raw_roles)
    if not roles and settings.auth_mode == "headers":
        # Authenticated by reverse proxy with no explicit role header -> default to member
        roles = ("member",)

    role_set = set(roles)
    is_admin = bool(role_set & {"founder", "admin"})
    is_editor = is_admin or ("editor" in role_set) or (
        settings.member_can_edit and "member" in role_set
    )
    can_view = is_editor or bool(role_set & {"member", "viewer"})

    if not can_view:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have permission to view this family tree.",
        )

    return AuthUser(
        email=email.lower(),
        display_name=display or email,
        roles=roles,
        can_view=can_view,
        can_edit=is_editor,
        can_admin=is_admin,
        auth_mode=settings.auth_mode,
    )


def require_viewer(
    request: Request, settings: Settings = Depends(get_settings)
) -> AuthUser:
    return resolve_user(request, settings)


def require_editor(user: AuthUser = Depends(require_viewer)) -> AuthUser:
    if not user.can_edit:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Editor or admin role required to modify records.",
        )
    return user


def require_admin(user: AuthUser = Depends(require_viewer)) -> AuthUser:
    if not user.can_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required for this operation.",
        )
    return user
