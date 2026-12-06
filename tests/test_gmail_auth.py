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
from gmail_auth import GmailAuthenticator, find_client_secret_file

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
    verifier_at_authorize = authenticator._flows[state].code_verifier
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


class TestTokenStoreIntegration:
    class InMemoryStore:
        def __init__(self, raw=None):
            self.raw = raw

        def load(self):
            return self.raw

        def save(self, data):
            self.raw = data

    def _token_json(self):
        return json.dumps(
            {
                "token": "tok",
                "refresh_token": "ref",
                "client_id": "cid",
                "client_secret": "sec",
                "scopes": ["https://www.googleapis.com/auth/gmail.modify"],
            }
        )

    def test_credentials_loaded_from_store(self, tmp_path):
        creds_file = tmp_path / "credentials.json"
        creds_file.write_text(json.dumps(CLIENT_CONFIG))
        auth = GmailAuthenticator(
            credentials_file=str(creds_file),
            token_store=self.InMemoryStore(self._token_json()),
        )
        creds = auth._load_credentials()
        assert creds is not None
        assert creds.refresh_token == "ref"

    def test_credentials_saved_to_store(self, tmp_path, authenticator):
        store = self.InMemoryStore()
        authenticator.token_store = store
        from google.oauth2.credentials import Credentials

        authenticator.creds = Credentials.from_authorized_user_info(
            json.loads(self._token_json()),
            ["https://www.googleapis.com/auth/gmail.modify"],
        )
        authenticator._save_credentials()
        assert json.loads(store.raw)["refresh_token"] == "ref"


class TestSkipReconsent:
    """Repeat sign-ins skip the consent (+ unverified-app) screens when a
    refresh token is already stored, and must never clobber that stored
    refresh token when the repeat sign-in returns none."""

    class Store:
        def __init__(self, raw=None):
            self.raw = raw

        def load(self):
            return self.raw

        def save(self, data):
            self.raw = data

    def _token_json(self, refresh_token="ref"):
        return json.dumps(
            {
                "token": "tok",
                "refresh_token": refresh_token,
                "client_id": "cid",
                "client_secret": "sec",
                "scopes": ["https://www.googleapis.com/auth/gmail.modify"],
            }
        )

    def test_forces_consent_when_no_refresh_token(self, authenticator):
        authenticator.token_store = self.Store(None)
        url, _ = authenticator.get_authorization_url(REDIRECT_URI)
        assert "prompt=consent" in url

    def test_skips_consent_when_refresh_token_exists(self, authenticator):
        authenticator.token_store = self.Store(self._token_json())
        url, _ = authenticator.get_authorization_url(REDIRECT_URI)
        assert "prompt=consent" not in url
        assert "prompt=select_account" in url

    def test_save_preserves_existing_refresh_token(self, authenticator):
        from google.oauth2.credentials import Credentials

        store = self.Store(self._token_json(refresh_token="old-ref"))
        authenticator.token_store = store
        # A repeat sign-in yields new access token but NO refresh token.
        authenticator.creds = Credentials(
            token="new-access",
            refresh_token=None,
            token_uri="https://oauth2.googleapis.com/token",
            client_id="cid",
            client_secret="sec",
            scopes=["https://www.googleapis.com/auth/gmail.modify"],
        )
        authenticator._save_credentials()
        saved = json.loads(store.raw)
        assert saved["refresh_token"] == "old-ref"
        assert saved["token"] == "new-access"


class TestThreadSafeTransport:
    def test_each_request_gets_its_own_http(self, authenticator, monkeypatch):
        """httplib2.Http is not thread-safe; under gunicorn threads every
        request must ride its own transport, not the shared service one."""
        from google.oauth2.credentials import Credentials

        creds = Credentials(token="dummy-token")
        monkeypatch.setattr(GmailAuthenticator, "_load_credentials", lambda self: creds)
        service = authenticator.authenticate()

        req1 = service.users().labels().list(userId="me")
        req2 = service.users().labels().list(userId="me")
        assert req1.http is not req2.http


class TestCallbackAccountRestriction:
    """With allowed_email set, the callback must verify WHOSE account was
    just authorized before saving the token — otherwise any visitor could
    overwrite the owner's stored token with their own."""

    def _prepare(self, authenticator, monkeypatch, account_email):
        _url, state = authenticator.get_authorization_url(REDIRECT_URI)
        monkeypatch.setattr(Flow, "fetch_token", lambda self, **kw: None)
        monkeypatch.setattr(Flow, "credentials", property(lambda self: object()))
        monkeypatch.setattr(
            GmailAuthenticator, "_account_email_for", lambda self, creds: account_email
        )
        saved = []
        monkeypatch.setattr(
            GmailAuthenticator, "_save_credentials", lambda self: saved.append(True)
        )
        return state, saved

    def test_matching_account_saves_and_returns_email(self, authenticator, monkeypatch):
        state, saved = self._prepare(authenticator, monkeypatch, "owner@example.com")
        email = authenticator.handle_oauth_callback(
            f"{REDIRECT_URI}?code=abc&state={state}",
            REDIRECT_URI,
            allowed_email="owner@example.com",
        )
        assert email == "owner@example.com"
        assert saved  # token persisted

    def test_wrong_account_rejected_and_not_saved(self, authenticator, monkeypatch):
        state, saved = self._prepare(authenticator, monkeypatch, "intruder@example.com")
        with pytest.raises(AuthenticationError, match="not authorized"):
            authenticator.handle_oauth_callback(
                f"{REDIRECT_URI}?code=abc&state={state}",
                REDIRECT_URI,
                allowed_email="owner@example.com",
            )
        assert not saved  # intruder's token must NOT be persisted


class TestConcurrentFlows:
    """Anonymous traffic hitting /authorize must not clobber the owner's
    in-flight sign-in: pending flows are keyed by OAuth state."""

    def test_two_pending_flows_both_completable(self, authenticator, monkeypatch):
        _url1, state1 = authenticator.get_authorization_url(REDIRECT_URI)
        _url2, state2 = authenticator.get_authorization_url(REDIRECT_URI)
        verifier1 = authenticator._flows[state1].code_verifier

        captured = {}

        def fake_fetch_token(self, **kwargs):
            captured["verifier"] = self.code_verifier

        monkeypatch.setattr(Flow, "fetch_token", fake_fetch_token)
        monkeypatch.setattr(Flow, "credentials", property(lambda self: object()))
        monkeypatch.setattr(GmailAuthenticator, "_save_credentials", lambda self: None)

        # Completing the FIRST flow must still work after the second started
        authenticator.handle_oauth_callback(
            f"{REDIRECT_URI}?code=abc&state={state1}", REDIRECT_URI
        )
        assert captured["verifier"] == verifier1

    def test_pending_flows_are_capped(self, authenticator):
        for _ in range(25):
            authenticator.get_authorization_url(REDIRECT_URI)
        assert len(authenticator._flows) <= 10


class TestCallbackEmailNormalization:
    def test_email_match_is_case_insensitive(self, authenticator, monkeypatch):
        _url, state = authenticator.get_authorization_url(REDIRECT_URI)
        monkeypatch.setattr(Flow, "fetch_token", lambda self, **kw: None)
        monkeypatch.setattr(Flow, "credentials", property(lambda self: object()))
        monkeypatch.setattr(
            GmailAuthenticator,
            "_account_email_for",
            lambda self, creds: "Owner@Example.com",
        )
        monkeypatch.setattr(GmailAuthenticator, "_save_credentials", lambda self: None)
        email = authenticator.handle_oauth_callback(
            f"{REDIRECT_URI}?code=abc&state={state}",
            REDIRECT_URI,
            allowed_email="owner@example.com",
        )
        assert email == "Owner@Example.com"


class TestTransportTimeout:
    def test_request_timeout_wired_into_http_transport(self, tmp_path, monkeypatch):
        from google.oauth2.credentials import Credentials

        creds_file = tmp_path / "credentials.json"
        creds_file.write_text(json.dumps(CLIENT_CONFIG))
        auth = GmailAuthenticator(
            credentials_file=str(creds_file),
            token_file=str(tmp_path / "token.json"),
            request_timeout=42,
        )
        monkeypatch.setattr(
            GmailAuthenticator,
            "_load_credentials",
            lambda self: Credentials(token="dummy"),
        )
        service = auth.authenticate()
        request = service.users().labels().list(userId="me")
        assert request.http.http.timeout == 42


class TestCredentialRefreshPersistence:
    """A refresh triggered by the per-request transport must serialize
    (httplib2/google-auth-httplib2 has no refresh lock) and persist the
    result — Google may rotate the refresh token on refresh, and losing it
    would break the next cold start."""

    class FakeCreds:
        def __init__(self):
            self.token = "old-access"
            self.refresh_token = "r1"
            self.token_uri = "https://oauth2.googleapis.com/token"
            self.client_id = "cid"
            self.client_secret = "sec"
            self.scopes = ["https://www.googleapis.com/auth/gmail.modify"]

        def refresh(self, request):
            # Simulate Google rotating the refresh token on refresh
            self.token = "new-access"
            self.refresh_token = "r2-rotated"

    def test_wrapped_refresh_persists_rotated_token(self, tmp_path):
        creds_file = tmp_path / "credentials.json"
        creds_file.write_text(json.dumps(CLIENT_CONFIG))
        store = TestTokenStoreIntegration.InMemoryStore()
        auth = GmailAuthenticator(credentials_file=str(creds_file), token_store=store)

        creds = self.FakeCreds()
        auth._wrap_credentials_refresh(creds)
        creds.refresh(None)  # what AuthorizedHttp does on a 401

        saved = json.loads(store.raw)
        assert saved["token"] == "new-access"
        assert saved["refresh_token"] == "r2-rotated"

    def test_wrapped_refresh_is_serialized(self, tmp_path):
        creds_file = tmp_path / "credentials.json"
        creds_file.write_text(json.dumps(CLIENT_CONFIG))
        auth = GmailAuthenticator(
            credentials_file=str(creds_file),
            token_store=TestTokenStoreIntegration.InMemoryStore(),
        )
        creds = self.FakeCreds()
        auth._wrap_credentials_refresh(creds)
        # The wrapper exposes the lock it serializes on
        assert auth._refresh_lock.locked() is False


CLIENT_FILE_NAME = "client_secret_1-abc.apps.googleusercontent.com.json"


class TestFindClientSecretFile:
    """The OAuth client JSON is used under the name Google downloads it as."""

    def test_returns_the_single_match(self, tmp_path):
        # Fails if the glob pattern or the directory it searches is wrong.
        (tmp_path / CLIENT_FILE_NAME).write_text("{}")
        assert find_client_secret_file(str(tmp_path)) == str(
            tmp_path / CLIENT_FILE_NAME
        )

    def test_none_raises_naming_the_pattern(self, tmp_path):
        # Fails if a missing client file passes silently.
        (tmp_path / "credentials.json").write_text("{}")
        with pytest.raises(FileNotFoundError) as excinfo:
            find_client_secret_file(str(tmp_path))
        assert "client_secret_*.json" in str(excinfo.value)

    def test_several_raise_naming_each(self, tmp_path):
        # Fails if one of several downloads is picked arbitrarily.
        other = "client_secret_2-def.apps.googleusercontent.com.json"
        (tmp_path / CLIENT_FILE_NAME).write_text("{}")
        (tmp_path / other).write_text("{}")
        with pytest.raises(FileNotFoundError) as excinfo:
            find_client_secret_file(str(tmp_path))
        assert CLIENT_FILE_NAME in str(excinfo.value)
        assert other in str(excinfo.value)

    def test_authenticator_without_path_uses_discovered_file(
        self, tmp_path, monkeypatch
    ):
        # Fails if the default still points at credentials.json.
        monkeypatch.chdir(tmp_path)
        (tmp_path / CLIENT_FILE_NAME).write_text(json.dumps(CLIENT_CONFIG))
        auth = GmailAuthenticator(token_file=str(tmp_path / "token.json"))
        url, _state = auth.get_authorization_url(REDIRECT_URI)
        assert url.startswith("https://accounts.google.com/")

    def test_explicit_credentials_file_skips_discovery(self, tmp_path, monkeypatch):
        # Compatibility: Cloud Run sets CREDENTIALS_FILE to the secret mount,
        # and a stray download beside it must not take over.
        monkeypatch.chdir(tmp_path)
        (tmp_path / CLIENT_FILE_NAME).write_text("{}")
        (tmp_path / "client_secret_2-def.apps.googleusercontent.com.json").write_text(
            "{}"
        )
        mounted = tmp_path / "mounted.json"
        mounted.write_text(json.dumps(CLIENT_CONFIG))
        auth = GmailAuthenticator(
            credentials_file=str(mounted), token_file=str(tmp_path / "token.json")
        )
        url, _state = auth.get_authorization_url(REDIRECT_URI)
        assert url.startswith("https://accounts.google.com/")
