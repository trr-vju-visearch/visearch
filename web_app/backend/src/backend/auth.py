"""Server-side BetterAuth session & GitHub org-owner verification (`trr-vju-visearch`)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import unquote

from fastapi import Depends, HTTPException, Request, status

from .config import BackendSettings, get_settings
from .db import db_session

SESSION_COOKIE_NAMES = (
    "__Secure-better-auth.session_token",
    "better-auth.session_token",
)


@dataclass(slots=True)
class AuthenticatedOwner:
    user_id: str
    name: str
    email: str
    org_role: str
    github_org: str
    session_id: str


def _verify_signed_cookie_value(raw_cookie: str, secret: str) -> str | None:
    """Verify BetterAuth / better-call HMAC-SHA256 signed cookie `<token>.<base64_sig>`."""
    decoded = unquote(raw_cookie).strip()
    if "." not in decoded:
        return None
    token, provided_sig = decoded.rsplit(".", 1)
    if not token or not provided_sig or not secret:
        return None

    digest = hmac.new(secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).digest()
    expected_b64 = base64.b64encode(digest).decode("ascii")
    expected_b64_nopad = expected_b64.rstrip("=")
    expected_b64url = base64.urlsafe_b64encode(digest).decode("ascii")
    expected_b64url_nopad = expected_b64url.rstrip("=")

    for candidate in (expected_b64, expected_b64_nopad, expected_b64url, expected_b64url_nopad):
        if hmac.compare_digest(provided_sig, candidate):
            return token
    return None


def _is_not_expired(raw_expires_at: object) -> bool:
    now_ms = int(time.time() * 1000)
    if isinstance(raw_expires_at, (int, float)):
        val = int(raw_expires_at)
        # Distinguish epoch seconds vs epoch milliseconds
        if val < 10_000_000_000:
            val *= 1000
        return val > now_ms
    if isinstance(raw_expires_at, str):
        stripped = raw_expires_at.strip()
        if stripped.isdigit():
            return _is_not_expired(int(stripped))
        try:
            dt = datetime.fromisoformat(stripped.replace("Z", "+00:00"))
            return int(dt.timestamp() * 1000) > now_ms
        except ValueError:
            return False
    return False


def _extract_session_token(request: Request, secret: str) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        bearer = auth_header[7:].strip()
        if bearer:
            # Accept either raw session token (forwarded by SvelteKit server proxy)
            # or signed `<token>.<sig>` if passed directly.
            if "." in bearer and secret:
                verified = _verify_signed_cookie_value(bearer, secret)
                if verified:
                    return verified
            return bearer

    for cookie_name in SESSION_COOKIE_NAMES:
        raw_cookie = request.cookies.get(cookie_name)
        if raw_cookie:
            if not secret:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="BETTER_AUTH_SECRET is not configured on backend.",
                )
            verified_token = _verify_signed_cookie_value(raw_cookie, secret)
            if verified_token:
                return verified_token
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid session cookie signature.",
            )
    return None


def require_org_owner(
    request: Request,
    settings: BackendSettings = Depends(get_settings),
) -> AuthenticatedOwner:
    """Enforce a valid, non-expired session belonging to an owner of `trr-vju-visearch`."""
    token = _extract_session_token(request, settings.better_auth_secret)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Sign in with a GitHub owner account.",
        )

    with db_session(settings.db_path) as conn:
        row = conn.execute(
            """
            SELECT
                s.id AS session_id,
                s.expires_at AS expires_at,
                u.id AS user_id,
                u.name AS name,
                u.email AS email,
                u.org_role AS org_role,
                u.github_org AS github_org
            FROM "session" s
            JOIN "user" u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()

    if row is None or not _is_not_expired(row["expires_at"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication session.",
        )

    org_role = (row["org_role"] or "").strip().lower()
    github_org = (row["github_org"] or "").strip().lower()
    expected_org = settings.github_org_name.strip().lower()

    if org_role != "owner" or (expected_org and github_org != expected_org):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Forbidden: Owner role in GitHub organization '{settings.github_org_name}' is required.",
        )

    return AuthenticatedOwner(
        user_id=str(row["user_id"]),
        name=str(row["name"]),
        email=str(row["email"]),
        org_role=org_role,
        github_org=github_org,
        session_id=str(row["session_id"]),
    )
