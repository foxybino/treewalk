"""Proxy Auth forward-auth + Treewalk internal RBAC role resolution.

Layer 1 (Proxy Auth reverse-proxy headers):
  - X-Auth-Email (or X-Auth-Request-Email / X-Forwarded-Email / Remote-Email)
  - X-Auth-Roles (or X-Auth-Request-Roles / X-Forwarded-Groups / Remote-Groups)
  - X-Auth-User  (or X-Auth-Request-User / X-Auth-Request-Preferred-Username)

Layer 2 (Treewalk internal RBAC stored in `app_users`):
  - Proxy `founder` ALWAYS holds immutable `founder` / `super_admin` privileges.
  - Otherwise, if an explicit `app_role` (viewer / editor / admin / super_admin) is
    assigned in Settings by a Founder or Super Admin, it overrides the default.
  - When `app_role` is `default`, permissions derive from the proxy auth roles.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status

from .config import Settings, get_settings
from .db import get_db

VALID_APP_ROLES = ("default", "viewer", "editor", "admin", "super_admin")


@dataclass(frozen=True)
class AuthUser:
    email: str
    display_name: str
    roles: tuple[str, ...]
    app_role: str
    is_founder: bool
    can_view: bool
    can_edit: bool
    can_admin: bool
    can_manage_users: bool
    auth_mode: str

    @property
    def primary_role(self) -> str:
        if self.is_founder:
            return "founder"
        if self.can_manage_users:
            return "super_admin"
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


def _sync_and_get_app_role(
    settings: Settings,
    email: str,
    display_name: str,
    homelab_roles: tuple[str, ...],
) -> str:
    """Return user's stored internal app_role, writing only on first login, role change, or >5m elapsed."""
    roles_csv = ",".join(homelab_roles)
    with get_db(settings) as conn:
        row = conn.execute(
            "SELECT app_role, display_name, homelab_roles, last_seen_at FROM app_users WHERE email = ?",
            (email,),
        ).fetchone()
        if row:
            needs_update = row["homelab_roles"] != roles_csv or (
                display_name and row["display_name"] != display_name
            )
            if not needs_update and row["last_seen_at"]:
                try:
                    last = datetime.strptime(
                        row["last_seen_at"], "%Y-%m-%dT%H:%M:%SZ"
                    ).replace(tzinfo=timezone.utc)
                    if (datetime.now(timezone.utc) - last).total_seconds() > 300:
                        needs_update = True
                except ValueError:
                    needs_update = True
            if needs_update:
                conn.execute(
                    """
                    UPDATE app_users
                    SET display_name = CASE WHEN ? != '' THEN ? ELSE display_name END,
                        homelab_roles = ?,
                        last_seen_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                    WHERE email = ?
                    """,
                    (display_name, display_name, roles_csv, email),
                )
            return row["app_role"]
        conn.execute(
            """
            INSERT INTO app_users (email, display_name, homelab_roles, app_role)
            VALUES (?, ?, ?, 'default')
            """,
            (email, display_name, roles_csv),
        )
        return "default"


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
        if settings.proxy_secret:
            supplied_secret = request.headers.get("x-treewalk-proxy-secret", "").strip()
            if not hmac.compare_digest(supplied_secret, settings.proxy_secret):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invalid or missing reverse-proxy shared secret.",
                )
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

    email = email.lower()
    roles = parse_roles(raw_roles)
    if not roles and settings.auth_mode == "headers":
        roles = ("member",)

    app_role = _sync_and_get_app_role(settings, email, display or email, roles)
    role_set = set(roles)
    is_founder = "founder" in role_set

    if is_founder:
        can_view = can_edit = can_admin = can_manage_users = True
    elif app_role == "super_admin":
        can_view = can_edit = can_admin = can_manage_users = True
    elif app_role == "admin":
        can_view = can_edit = can_admin = True
        can_manage_users = False
    elif app_role == "editor":
        can_view = can_edit = True
        can_admin = can_manage_users = False
    elif app_role == "viewer":
        can_view = True
        can_edit = can_admin = can_manage_users = False
    else:
        # 'default' -> inherit from proxy auth roles
        can_manage_users = False
        can_admin = "admin" in role_set
        can_edit = can_admin or ("editor" in role_set) or (
            settings.member_can_edit and "member" in role_set
        )
        can_view = can_edit or bool(role_set & {"member", "viewer"})

    if not can_view:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account does not have permission to view this family tree.",
        )

    return AuthUser(
        email=email,
        display_name=display or email,
        roles=roles,
        app_role=app_role,
        is_founder=is_founder,
        can_view=can_view,
        can_edit=can_edit,
        can_admin=can_admin,
        can_manage_users=can_manage_users,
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


def require_super_admin(user: AuthUser = Depends(require_viewer)) -> AuthUser:
    if not user.can_manage_users:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Founder or Super Admin role required for user and role management.",
        )
    return user
