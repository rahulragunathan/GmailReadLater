"""
Gmail OAuth 2.0 Authentication Module

This module handles OAuth 2.0 authentication with the Gmail API, including
credential management, token storage, and automatic token refresh. It supports
web-based OAuth flow with dynamic redirect URIs derived from the request host.

Authentication Flow (Web-based):
    1. App checks if valid credentials exist via needs_authorization()
    2. If authorization needed, app redirects to /authorize route
    3. get_authorization_url() generates OAuth URL with dynamic redirect URI
    4. User is redirected to Google for consent
    5. Google redirects back to /oauth2callback with authorization code
    6. handle_oauth_callback() exchanges code for credentials
    7. Credentials are saved to token.json for future use
    8. On subsequent runs, loads saved credentials
    9. Automatically refreshes expired tokens when possible

Key Methods:
    - needs_authorization(): Check if OAuth flow is needed
    - get_authorization_url(redirect_uri): Generate OAuth URL with dynamic redirect
    - handle_oauth_callback(response, redirect_uri): Exchange auth code for tokens
    - authenticate(): Build Gmail service (requires valid credentials)

Security:
    - Credentials stored in JSON format (token.json)
    - Never commit credentials or tokens to version control
    - Tokens are automatically refreshed when expired
    - Uses OAuth 2.0 with minimal required scopes
    - Redirect URIs must be registered in Google Cloud Console

Required Files:
    - client_secret_*.json: the OAuth 2.0 client JSON, under the name Google
      downloads it as (or the path in CREDENTIALS_FILE)
    - token.json: Auto-generated file storing user authentication tokens

Environment:
    This module uses the gmail.modify scope which allows:
    - Reading email content and metadata
    - Modifying labels (adding/removing)
    - Moving emails to trash

Example:
    # Check if authorization is needed
    >>> auth = GmailAuthenticator()
    >>> if auth.needs_authorization():
    ...     url, state = auth.get_authorization_url("http://localhost:5000/oauth2callback")
    ...     # Redirect user to url, handle callback
    >>> service = auth.authenticate()
    >>> # Use service for Gmail API calls
"""

import glob
import json
import os
import threading

import httplib2
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from googleapiclient.http import HttpRequest
from exceptions import AuthenticationError
from logger import AppLogger
from token_store import LocalFileTokenStore

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


CLIENT_SECRET_PATTERN = "client_secret_*.json"


def find_client_secret_file(directory="."):
    """Return the one OAuth client JSON in ``directory``, under the name Google
    downloads it as (``client_secret_<id>.apps.googleusercontent.com.json``).

    Exactly one must exist. None, or several (an old download left beside a
    new one), raises FileNotFoundError naming what was found, rather than
    guessing which client to sign in with.
    """
    matches = sorted(
        path
        for path in glob.glob(os.path.join(directory, CLIENT_SECRET_PATTERN))
        if os.path.isfile(path)
    )
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise FileNotFoundError(
            f"No {CLIENT_SECRET_PATTERN} found in '{directory}'. Download the "
            "OAuth client JSON from Google Cloud Console and leave it in the "
            "project root under its downloaded name (see docs/GMAIL_SETUP.md)."
        )
    names = ", ".join(os.path.basename(path) for path in matches)
    raise FileNotFoundError(
        f"Several {CLIENT_SECRET_PATTERN} files found in '{directory}': {names}. "
        "Keep only the current client's file."
    )


class GmailAuthenticator:
    # Cap on concurrently pending sign-in flows, so anonymous traffic to
    # /authorize can't grow the pending-flow map without bound
    _MAX_PENDING_FLOWS = 10

    def __init__(
        self,
        credentials_file=None,
        token_file="token.json",
        token_store=None,
        request_timeout=None,
    ):
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.token_store = token_store or LocalFileTokenStore(token_file)
        self.request_timeout = request_timeout
        self.creds = None
        self.service = None
        # Serializes token refreshes triggered by the per-request transports
        # (google_auth_httplib2 has no refresh lock) and persists the result
        self._refresh_lock = threading.Lock()
        # Pending OAuth flows keyed by state, so concurrent /authorize
        # requests (anonymous internet traffic redirected to sign-in) don't
        # clobber the owner's in-flight PKCE code verifier. Guarded by a
        # lock for gunicorn threads.
        self._flows = {}
        self._flows_lock = threading.Lock()
        self.logger = AppLogger(
            os.path.splitext(os.path.basename(__file__))[0]
        ).get_logger()

    def _load_credentials(self) -> Credentials | None:
        """Load credentials from the token store."""
        raw = self.token_store.load()
        if not raw:
            return None

        try:
            return Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
        except (json.JSONDecodeError, ValueError) as e:
            self.logger.warning(f"Failed to load stored token: {e}")
            return None

    def _has_stored_refresh_token(self) -> bool:
        """True when the token store already holds a refresh token, so a
        repeat sign-in need not force the consent screen to obtain one."""
        raw = self.token_store.load()
        if not raw:
            return False
        try:
            return bool(json.loads(raw).get("refresh_token"))
        except (json.JSONDecodeError, ValueError):
            return False

    def _save_credentials(self):
        """Save credentials to JSON file."""
        if not self.creds:
            return

        refresh_token = self.creds.refresh_token
        if not refresh_token:
            # A repeat sign-in without prompt=consent returns a new access
            # token but no refresh token; keep the existing stored one rather
            # than clobbering it with None, which would break silent refresh.
            existing = self.token_store.load()
            if existing:
                try:
                    refresh_token = json.loads(existing).get("refresh_token")
                except (json.JSONDecodeError, ValueError):
                    refresh_token = None

        token_data = {  # persisted via self.token_store below
            "token": self.creds.token,
            "refresh_token": refresh_token,
            "token_uri": self.creds.token_uri,
            "client_id": self.creds.client_id,
            "client_secret": self.creds.client_secret,
            "scopes": list(self.creds.scopes) if self.creds.scopes else SCOPES,
        }

        self.token_store.save(json.dumps(token_data))

    def get_authorization_url(self, redirect_uri: str) -> tuple[str, str]:
        """
        Generate OAuth authorization URL for web-based flow.

        Args:
            redirect_uri: The callback URL (e.g., "http://localhost:5000/oauth2callback"
                         or "http://100.94.123.45:5000/oauth2callback")

        Returns:
            Tuple of (authorization_url, state) where state should be stored in session
        """
        # Resolved per sign-in, not at construction: importing the app must
        # not fail on a fresh clone that has no client file yet.
        credentials_file = self.credentials_file or find_client_secret_file()
        if not os.path.exists(credentials_file):
            self.logger.error(f"Credentials file '{credentials_file}' not found")
            raise FileNotFoundError(
                f"'{credentials_file}' not found. "
                "Please download your OAuth 2.0 credentials from Google Cloud Console."
            )

        flow = Flow.from_client_secrets_file(
            credentials_file,
            scopes=SCOPES,
            redirect_uri=redirect_uri,
        )

        # Force the consent screen only when we still need a refresh token.
        # Once one is stored, repeat sign-ins (e.g. on a new device) use
        # select_account, skipping the consent + unverified-app screens. The
        # returning flow yields no new refresh token, and _save_credentials
        # preserves the stored one so silent refresh keeps working.
        prompt = "select_account" if self._has_stored_refresh_token() else "consent"
        authorization_url, state = flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt=prompt,
        )

        with self._flows_lock:
            # Bound the map: drop the oldest pending flow if at capacity
            if len(self._flows) >= self._MAX_PENDING_FLOWS:
                oldest = next(iter(self._flows))
                del self._flows[oldest]
            self._flows[state] = flow

        self.logger.info(
            f"Generated authorization URL with redirect_uri: {redirect_uri}"
        )
        return authorization_url, state

    def handle_oauth_callback(
        self,
        authorization_response: str,
        redirect_uri: str,
        allowed_email: str | None = None,
    ) -> str | None:
        """
        Handle the OAuth callback and exchange authorization code for credentials.

        Args:
            authorization_response: The full callback URL with authorization code
            redirect_uri: The same redirect_uri used in get_authorization_url
            allowed_email: When set, the account that was just authorized must
                match this address or the token is discarded — without this
                check any visitor could overwrite the owner's stored token
                with their own account's.

        Returns:
            The authorized account's email when allowed_email was given,
            otherwise None.

        Raises:
            AuthenticationError: If the state has no matching pending flow
                (the token exchange must reuse the exact Flow that generated
                the authorization URL — it holds the PKCE code verifier), or
                if the authorized account is not allowed_email.
        """
        state = self._state_from_response(authorization_response)
        with self._flows_lock:
            flow = self._flows.pop(state, None) if state else None
        if flow is None:
            raise AuthenticationError(
                "OAuth sign-in could not be matched to a pending request "
                "(the PKCE code verifier is missing — did the server restart, "
                "or the sign-in link expire?). Visit /authorize to restart."
            )

        flow.redirect_uri = redirect_uri
        flow.fetch_token(authorization_response=authorization_response)
        creds = flow.credentials

        email = None
        if allowed_email:
            email = self._account_email_for(creds)
            if email.lower() != allowed_email.lower():
                self.logger.warning(
                    f"Rejected OAuth callback from non-owner account: {email}"
                )
                raise AuthenticationError(
                    f"Google account {email} is not authorized to use this app."
                )

        self.creds = creds
        self.logger.info("OAuth callback successful, saving credentials")
        self._save_credentials()
        return email

    @staticmethod
    def _state_from_response(authorization_response: str) -> str | None:
        """Extract the OAuth 'state' parameter from the callback URL."""
        from urllib.parse import parse_qs, urlparse

        params = parse_qs(urlparse(authorization_response).query)
        values = params.get("state")
        return values[0] if values else None

    def _wrap_credentials_refresh(self, creds):
        """
        Wrap a credentials object's refresh() so that refreshes are
        serialized by a lock and the (possibly rotated) token is written
        back to the store. The per-request transports share this one
        credentials object; without the lock concurrent 401-triggered
        refreshes could race, and without the write-back a rotated refresh
        token would be lost on the next cold start.
        """
        inner_refresh = creds.refresh

        def locked_persisting_refresh(request):
            with self._refresh_lock:
                inner_refresh(request)
                self.creds = creds
                self._save_credentials()

        creds.refresh = locked_persisting_refresh
        return creds

    def _account_email_for(self, creds) -> str:
        """Look up the email address of the account behind credentials."""
        service = build("gmail", "v1", credentials=creds)
        profile = service.users().getProfile(userId="me").execute()
        return profile.get("emailAddress", "")

    def needs_authorization(self) -> bool:
        """
        Check if new authorization is needed.

        Returns:
            True if user needs to go through OAuth flow, False if valid credentials exist
        """
        self.creds = self._load_credentials()

        if not self.creds:
            return True

        if self.creds.valid:
            return False

        if self.creds.expired and self.creds.refresh_token:
            try:
                self.logger.info("Refreshing expired credentials")
                self.creds.refresh(Request())
                self._save_credentials()
                return False
            except Exception as e:
                self.logger.warning(f"Failed to refresh credentials: {e}")
                return True

        return True

    def authenticate(self):
        """
        Authenticate and return Gmail API service.

        This method assumes credentials already exist (either from token file
        or from a completed OAuth flow). Use needs_authorization() to check
        if OAuth flow is needed first.

        Raises:
            ValueError: If no valid credentials are available
        """
        self.logger.info(f"Loading existing credentials from {self.token_store}")
        self.creds = self._load_credentials()

        if not self.creds or not self.creds.valid:
            if self.creds and self.creds.expired and self.creds.refresh_token:
                self.logger.info("Refreshing expired credentials")
                self.creds.refresh(Request())
                self._save_credentials()
            else:
                raise ValueError(
                    "No valid credentials available. OAuth authorization required."
                )

        self._wrap_credentials_refresh(self.creds)

        self.logger.info("Building Gmail API service (thread-safe transport)")
        # httplib2.Http is NOT thread-safe. Concurrent requests (threaded
        # dev server, gunicorn --threads) must not share one transport, so
        # every HttpRequest gets a fresh AuthorizedHttp via requestBuilder.
        # Each transport carries a socket timeout so a blackholed connection
        # can't pin a worker thread indefinitely.
        creds = self.creds
        timeout = self.request_timeout

        def _new_http():
            return httplib2.Http(timeout=timeout)

        def _thread_safe_request(http, *args, **kwargs):
            return HttpRequest(AuthorizedHttp(creds, http=_new_http()), *args, **kwargs)

        self.service = build(
            "gmail",
            "v1",
            http=AuthorizedHttp(creds, http=_new_http()),
            requestBuilder=_thread_safe_request,
            static_discovery=True,
        )
        return self.service
