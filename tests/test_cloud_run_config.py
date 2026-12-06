"""
Phase 2 TDD: container-readiness config, redirect URI resolution, session
cookie hardening, and the app-level auth gate for public deployment.
"""

import os
import subprocess
import sys

import pytest

from config import Config


class TestConfigDefaults:
    def test_host_defaults_to_loopback(self):
        assert Config.HOST == "127.0.0.1"

    def test_app_base_url_defaults_to_none(self):
        assert Config.APP_BASE_URL is None

    def test_secure_cookies_default_off(self):
        assert Config.SECURE_COOKIES is False

    def test_allowed_user_email_defaults_to_none(self):
        assert Config.ALLOWED_USER_EMAIL is None

    def test_credentials_file_defaults_to_none(self):
        # Fails if a fixed default name hides the client_secret_*.json lookup.
        assert Config.CREDENTIALS_FILE is None

    def test_token_file_default(self):
        assert Config.TOKEN_FILE == "token.json"

    def test_token_gcs_bucket_defaults_to_none(self):
        assert Config.TOKEN_GCS_BUCKET is None


class TestRedirectUri:
    def test_uses_app_base_url_when_set(self, app_module, client, monkeypatch):
        monkeypatch.setattr(
            app_module.Config, "APP_BASE_URL", "https://app.example.run.app"
        )
        with app_module.app.test_request_context("/authorize"):
            assert (
                app_module.get_redirect_uri()
                == "https://app.example.run.app/oauth2callback"
            )

    def test_strips_trailing_slash_from_base_url(self, app_module, monkeypatch):
        monkeypatch.setattr(
            app_module.Config, "APP_BASE_URL", "https://app.example.run.app/"
        )
        with app_module.app.test_request_context("/authorize"):
            assert (
                app_module.get_redirect_uri()
                == "https://app.example.run.app/oauth2callback"
            )

    def test_falls_back_to_request_host(self, app_module, monkeypatch):
        monkeypatch.setattr(app_module.Config, "APP_BASE_URL", None)
        with app_module.app.test_request_context(
            "/authorize", base_url="http://127.0.0.1:5000"
        ):
            assert (
                app_module.get_redirect_uri() == "http://127.0.0.1:5000/oauth2callback"
            )


class TestSessionCookieFlags:
    def test_httponly_and_samesite_always_set(self, app_module):
        assert app_module.app.config["SESSION_COOKIE_HTTPONLY"] is True
        assert app_module.app.config["SESSION_COOKIE_SAMESITE"] == "Lax"


class TestAuthGate:
    """With ALLOWED_USER_EMAIL set, every route requires a session
    authenticated as that account; without it (local dev) behavior is
    unchanged."""

    OWNER = "owner@example.com"

    @pytest.fixture
    def gated(self, app_module, monkeypatch):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", self.OWNER)
        # Deterministic session epoch so a valid session just needs epoch 0.
        monkeypatch.setattr(app_module, "get_session_epoch", lambda: 0)
        return app_module

    def test_unauthenticated_page_request_redirects_to_authorize(
        self, gated, fake_manager, client
    ):
        response = client.get("/")
        assert response.status_code == 302
        assert "/authorize" in response.headers["Location"]

    def test_unauthenticated_api_request_gets_401(self, gated, fake_manager, client):
        response = client.post("/api/bulk/mark-read", json={"message_ids": ["m1"]})
        assert response.status_code == 401
        assert response.get_json()["success"] is False

    def test_authenticated_owner_session_passes(self, gated, fake_manager, client):
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
            session["session_epoch"] = 0
        assert client.get("/").status_code == 200

    def test_wrong_account_session_rejected(self, gated, fake_manager, client):
        with client.session_transaction() as session:
            session["authenticated_user"] = "intruder@example.com"
        response = client.get("/")
        assert response.status_code == 403

    def test_static_and_oauth_routes_exempt(
        self, gated, app_module, client, monkeypatch
    ):
        monkeypatch.setattr(app_module, "service", None)
        monkeypatch.setattr(app_module, "gmail_manager", None)
        monkeypatch.setattr(
            app_module.authenticator,
            "get_authorization_url",
            lambda redirect_uri: ("https://accounts.google.com/auth?x=1", "state123"),
        )
        response = client.get("/authorize")
        assert response.status_code == 302
        assert "accounts.google.com" in response.headers["Location"]

    def test_gate_disabled_without_allowed_email(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", None)
        assert client.get("/").status_code == 200


class TestOAuthCallbackHardening:
    """Callback must verify the session's state, return real error codes
    without leaking internals, and rebuild the Gmail service after a
    successful re-authorization."""

    def _visit_callback(self, app_module, client, monkeypatch, handler):
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            handler,
            raising=True,
        )
        with client.session_transaction() as session:
            session["oauth_state"] = "state-abc"
            session["oauth_redirect_uri"] = "http://127.0.0.1:5000/oauth2callback"
        return client.get("/oauth2callback?code=x&state=state-abc")

    def test_state_mismatch_rejected_before_token_exchange(
        self, app_module, client, monkeypatch
    ):
        called = []
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            lambda *a, **kw: called.append(True),
        )
        with client.session_transaction() as session:
            session["oauth_state"] = "state-abc"
        response = client.get("/oauth2callback?code=x&state=EVIL")
        assert response.status_code == 403
        assert not called

    def test_missing_session_state_rejected(self, app_module, client, monkeypatch):
        called = []
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            lambda *a, **kw: called.append(True),
        )
        response = client.get("/oauth2callback?code=x&state=anything")
        assert response.status_code == 403
        assert not called

    def test_not_authorized_returns_403(self, app_module, client, monkeypatch):
        from exceptions import AuthenticationError

        def reject(*a, **kw):
            raise AuthenticationError("Google account x is not authorized")

        response = self._visit_callback(app_module, client, monkeypatch, reject)
        assert response.status_code == 403

    def test_internal_error_returns_400_without_leaking_details(
        self, app_module, client, monkeypatch
    ):
        def boom(*a, **kw):
            raise RuntimeError("secret-internal-detail-xyz")

        response = self._visit_callback(app_module, client, monkeypatch, boom)
        assert response.status_code == 400
        assert b"secret-internal-detail-xyz" not in response.data

    def test_successful_reauth_resets_gmail_service(
        self, app_module, client, monkeypatch
    ):
        sentinel = object()
        monkeypatch.setattr(app_module, "service", sentinel)
        monkeypatch.setattr(app_module, "gmail_manager", sentinel)
        response = self._visit_callback(
            app_module, client, monkeypatch, lambda *a, **kw: "owner@example.com"
        )
        assert response.status_code == 302
        assert app_module.service is None
        assert app_module.gmail_manager is None


class TestGateEmailCaseInsensitivity:
    def test_case_differences_do_not_lock_out_owner(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(
            app_module.Config, "ALLOWED_USER_EMAIL", "Owner@Example.com"
        )
        monkeypatch.setattr(app_module, "get_session_epoch", lambda: 0)
        with client.session_transaction() as session:
            session["authenticated_user"] = "owner@example.com"
            session["session_epoch"] = 0
        assert client.get("/").status_code == 200


class TestDebugKeyInterlock:
    def test_debug_fallback_secret_refused_when_gate_enabled(self):
        env = {
            **os.environ,
            "FLASK_DEBUG": "true",
            "FLASK_SECRET_KEY": "",
            "ALLOWED_USER_EMAIL": "owner@example.com",
        }
        result = subprocess.run(
            [sys.executable, "-c", "import config"],
            env=env,
            capture_output=True,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        )
        assert result.returncode != 0
        assert b"FLASK_SECRET_KEY" in result.stderr


class TestAllowedEmailParsing:
    def test_surrounding_whitespace_and_newline_are_stripped(self):
        """A trailing newline is easy to introduce when the email is sourced
        from a Secret Manager secret; without stripping it would silently
        lock the owner out (the gate compare would never match)."""
        env = {
            **os.environ,
            "FLASK_SECRET_KEY": "x",
            "ALLOWED_USER_EMAIL": "  owner@example.com\n",
        }
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "import config; print(repr(config.Config.ALLOWED_USER_EMAIL))",
            ],
            env=env,
            capture_output=True,
            text=True,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "'owner@example.com'"
