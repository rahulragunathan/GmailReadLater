"""
OAuth flow tests: PKCE code-verifier continuity between the authorize and
callback steps (google-auth-oauthlib >= 1.x enables PKCE by default, and
Google rejects the token exchange with "invalid_grant: Missing code
verifier" if the callback uses a different Flow than the one that
generated the authorization URL).
"""

import json

import pytest
from google_auth_oauthlib.flow import Flow

from exceptions import AuthenticationError
from gmail_auth import GmailAuthenticator

CLIENT_CONFIG = {
    "web": {
        "client_id": "test-client-id.apps.googleusercontent.com",
        "project_id": "test-project",
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "client_secret": "test-secret",
        "redirect_uris": ["http://localhost:5000/oauth2callback"],
    }
}

REDIRECT_URI = "http://localhost:5000/oauth2callback"


@pytest.fixture
def authenticator(tmp_path):
    creds_file = tmp_path / "credentials.json"
    creds_file.write_text(json.dumps(CLIENT_CONFIG))
    return GmailAuthenticator(
        credentials_file=str(creds_file), token_file=str(tmp_path / "token.json")
    )


def test_authorization_url_includes_pkce_challenge(authenticator):
    url, _state = authenticator.get_authorization_url(REDIRECT_URI)
    assert "code_challenge=" in url
    assert "code_challenge_method=S256" in url


def test_callback_reuses_flow_and_code_verifier(authenticator, monkeypatch):
    _url, state = authenticator.get_authorization_url(REDIRECT_URI)
    verifier_at_authorize = authenticator._flow.code_verifier
    assert verifier_at_authorize

    captured = {}

    def fake_fetch_token(self, **kwargs):
        captured["verifier"] = self.code_verifier

    monkeypatch.setattr(Flow, "fetch_token", fake_fetch_token)
    monkeypatch.setattr(Flow, "credentials", property(lambda self: object()))
    monkeypatch.setattr(GmailAuthenticator, "_save_credentials", lambda self: None)

    authenticator.handle_oauth_callback(
        f"{REDIRECT_URI}?code=abc&state={state}", REDIRECT_URI
    )

    assert captured["verifier"] == verifier_at_authorize


def test_callback_without_prior_authorize_raises_clear_error(authenticator):
    with pytest.raises(AuthenticationError, match="/authorize"):
        authenticator.handle_oauth_callback(f"{REDIRECT_URI}?code=abc", REDIRECT_URI)
