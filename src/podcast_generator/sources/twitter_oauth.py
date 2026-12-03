"""X (Twitter) OAuth 2.0 PKCE authentication and token refresh."""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import urllib.parse
import webbrowser
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import httpx

from podcast_generator.config import TwitterConfig
from podcast_generator.models import OAuthToken, utc_now
from podcast_generator.storage.state import StateStore

X_AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
X_TOKEN_URL = "https://api.x.com/2/oauth2/token"
X_USERS_ME_URL = "https://api.x.com/2/users/me"
X_REQUIRED_SCOPES = ("bookmark.read", "tweet.read", "users.read", "offline.access")


def generate_pkce_pair() -> tuple[str, str]:
    """Return (code_verifier, code_challenge) for OAuth 2.0 S256 PKCE."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


class TwitterOAuthError(RuntimeError):
    """Raised when X OAuth 2.0 authorization or token refresh fails."""


class TwitterOAuthClient:
    """Manages X API v2 OAuth 2.0 PKCE login and automatic refresh-token rotation."""

    PROVIDER = "twitter"

    def __init__(self, config: TwitterConfig, store: StateStore) -> None:
        self.config = config
        self.store = store

    def _require_client_id(self) -> str:
        if not self.config.client_id:
            raise TwitterOAuthError(
                "X_CLIENT_ID is not configured. Set X_CLIENT_ID in your .env file."
            )
        return self.config.client_id

    def build_authorization_url(self, state: str, code_challenge: str) -> str:
        client_id = self._require_client_id()
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": self.config.redirect_uri,
            "scope": " ".join(X_REQUIRED_SCOPES),
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{X_AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"

    def _basic_auth(self) -> tuple[str, str] | None:
        if self.config.client_id and self.config.client_secret:
            return (self.config.client_id, self.config.client_secret)
        return None

    async def exchange_code(self, code: str, code_verifier: str) -> OAuthToken:
        """Exchange an authorization code for access + refresh tokens and fetch user ID."""
        client_id = self._require_client_id()
        data = {
            "code": code,
            "grant_type": "authorization_code",
            "client_id": client_id,
            "redirect_uri": self.config.redirect_uri,
            "code_verifier": code_verifier,
        }
        async with httpx.AsyncClient(timeout=20.0) as http:
            resp = await http.post(
                X_TOKEN_URL,
                data=data,
                auth=self._basic_auth(),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if resp.status_code >= 400:
                raise TwitterOAuthError(
                    f"X token exchange failed ({resp.status_code}): {resp.text}"
                )
            payload = resp.json()
            token = self._payload_to_token(payload)

            # Resolve authenticated user ID once so bookmark sync doesn't need extra calls
            me_resp = await http.get(
                X_USERS_ME_URL,
                headers={"Authorization": f"Bearer {token.access_token}"},
            )
            if me_resp.status_code == 200:
                user_data = me_resp.json().get("data", {})
                token.user_id = user_data.get("id")
                token.username = user_data.get("username")

        self.store.save_token(token)
        return token

    async def refresh_token(self, token: OAuthToken) -> OAuthToken:
        """Use a stored refresh token to mint a fresh access token."""
        if not token.refresh_token:
            raise TwitterOAuthError(
                "No refresh token stored for X. Re-run `podcast-gen auth twitter`."
            )
        client_id = self._require_client_id()
        data = {
            "refresh_token": token.refresh_token,
            "grant_type": "refresh_token",
            "client_id": client_id,
        }
        async with httpx.AsyncClient(timeout=20.0) as http:
            resp = await http.post(
                X_TOKEN_URL,
                data=data,
                auth=self._basic_auth(),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            if resp.status_code >= 400:
                raise TwitterOAuthError(
                    f"X token refresh failed ({resp.status_code}): {resp.text}"
                )
            payload = resp.json()

        refreshed = self._payload_to_token(payload)
        refreshed.user_id = token.user_id
        refreshed.username = token.username
        if not refreshed.refresh_token:
            refreshed.refresh_token = token.refresh_token
        self.store.save_token(refreshed)
        return refreshed

    async def get_valid_token(self) -> OAuthToken:
        """Return a non-expired X OAuth token, refreshing automatically when needed."""
        token = self.store.get_token(self.PROVIDER)
        if token is None:
            raise TwitterOAuthError(
                "Not authenticated with X yet. Run `podcast-gen auth twitter` first."
            )
        if token.is_expired():
            token = await self.refresh_token(token)
        return token

    async def login_interactive(
        self,
        open_browser: bool = True,
        timeout_seconds: int = 300,
    ) -> OAuthToken:
        """Run a local OAuth 2.0 PKCE browser login flow and persist tokens."""
        verifier, challenge = generate_pkce_pair()
        expected_state = secrets.token_urlsafe(24)
        auth_url = self.build_authorization_url(expected_state, challenge)

        parsed = urllib.parse.urlparse(self.config.redirect_uri)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8765
        expected_path = parsed.path or "/callback"

        callback_result: dict[str, str | None] = {"code": None, "state": None, "error": None}
        done_event = threading.Event()

        class _CallbackHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                req = urllib.parse.urlparse(self.path)
                if req.path != expected_path:
                    self.send_response(404)
                    self.end_headers()
                    return
                query = urllib.parse.parse_qs(req.query)
                callback_result["code"] = (query.get("code") or [None])[0]
                callback_result["state"] = (query.get("state") or [None])[0]
                callback_result["error"] = (query.get("error") or [None])[0]

                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                if callback_result["error"]:
                    body = "<h2>Authorization failed.</h2><p>You can close this tab.</p>"
                else:
                    body = (
                        "<h2>X authorization received!</h2>"
                        "<p>You can close this tab and return to your terminal.</p>"
                    )
                self.wfile.write(body.encode("utf-8"))
                done_event.set()

            def log_message(self, format: str, *args: Any) -> None:
                return

        server = HTTPServer((host, port), _CallbackHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        print(f"\nAuthorize Podcast Generator with X by opening:\n\n  {auth_url}\n")
        if open_browser:
            webbrowser.open(auth_url)

        try:
            finished = done_event.wait(timeout=timeout_seconds)
        finally:
            server.shutdown()
            server.server_close()

        if not finished:
            raise TwitterOAuthError("Timed out waiting for X OAuth callback.")
        if callback_result["error"]:
            raise TwitterOAuthError(f"X OAuth denied: {callback_result['error']}")
        if callback_result["state"] != expected_state:
            raise TwitterOAuthError("OAuth state mismatch; aborting login.")
        if not callback_result["code"]:
            raise TwitterOAuthError("No authorization code received from X.")

        return await self.exchange_code(callback_result["code"], verifier)

    def _payload_to_token(self, payload: dict[str, Any]) -> OAuthToken:
        expires_in = payload.get("expires_in")
        expires_at = (
            utc_now() + timedelta(seconds=int(expires_in))
            if expires_in is not None
            else None
        )
        return OAuthToken(
            provider=self.PROVIDER,
            access_token=payload["access_token"],
            refresh_token=payload.get("refresh_token"),
            token_type=payload.get("token_type", "bearer"),
            scope=payload.get("scope"),
            expires_at=expires_at,
        )
