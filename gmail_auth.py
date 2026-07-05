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
    - credentials.json: OAuth 2.0 client credentials from Google Cloud Console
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

import json
import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
from exceptions import AuthenticationError
from logger import AppLogger

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


class GmailAuthenticator:
    def __init__(self, credentials_file="credentials.json", token_file="token.json"):
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.creds = None
        self.service = None
        self._flow = None  # Cached flow for OAuth callback
        self.logger = AppLogger(
            os.path.splitext(os.path.basename(__file__))[0]
        ).get_logger()

    def _load_credentials(self) -> Credentials | None:
        """Load credentials from JSON file."""
        if not os.path.exists(self.token_file):
            return None

        try:
            with open(self.token_file, "r") as token:
                token_data = json.load(token)
                return Credentials.from_authorized_user_info(token_data, SCOPES)
        except (json.JSONDecodeError, ValueError) as e:
            self.logger.warning(f"Failed to load token file: {e}")
            return None

    def _save_credentials(self):
        """Save credentials to JSON file."""
        if not self.creds:
            return

        token_data = {
            "token": self.creds.token,
            "refresh_token": self.creds.refresh_token,
            "token_uri": self.creds.token_uri,
            "client_id": self.creds.client_id,
            "client_secret": self.creds.client_secret,
            "scopes": list(self.creds.scopes) if self.creds.scopes else SCOPES,
        }

        with open(self.token_file, "w") as token:
            json.dump(token_data, token)

    def get_authorization_url(self, redirect_uri: str) -> tuple[str, str]:
        """
        Generate OAuth authorization URL for web-based flow.

        Args:
            redirect_uri: The callback URL (e.g., "http://localhost:5000/oauth2callback"
                         or "http://100.94.123.45:5000/oauth2callback")

        Returns:
            Tuple of (authorization_url, state) where state should be stored in session
        """
        if not os.path.exists(self.credentials_file):
            self.logger.error(f"Credentials file '{self.credentials_file}' not found")
            raise FileNotFoundError(
                f"'{self.credentials_file}' not found. "
                "Please download your OAuth 2.0 credentials from Google Cloud Console."
            )

        self._flow = Flow.from_client_secrets_file(
            self.credentials_file,
            scopes=SCOPES,
            redirect_uri=redirect_uri,
        )

        authorization_url, state = self._flow.authorization_url(
            access_type="offline",
            include_granted_scopes="true",
            prompt="consent",  # Force consent to ensure refresh token is returned
        )

        self.logger.info(
            f"Generated authorization URL with redirect_uri: {redirect_uri}"
        )
        return authorization_url, state

    def handle_oauth_callback(
        self, authorization_response: str, redirect_uri: str
    ) -> bool:
        """
        Handle the OAuth callback and exchange authorization code for credentials.

        Args:
            authorization_response: The full callback URL with authorization code
            redirect_uri: The same redirect_uri used in get_authorization_url

        Returns:
            True if authentication succeeded

        Raises:
            AuthenticationError: If no flow was started in this process.
                The token exchange must reuse the exact Flow that generated
                the authorization URL — it holds the PKCE code verifier, and
                Google rejects the exchange without it ("invalid_grant:
                Missing code verifier").
        """
        flow = self._flow
        if flow is None:
            raise AuthenticationError(
                "OAuth sign-in was not started in this server session, so the "
                "PKCE code verifier is missing (did the server restart "
                "mid-sign-in?). Visit /authorize to restart sign-in."
            )

        flow.redirect_uri = redirect_uri
        flow.fetch_token(authorization_response=authorization_response)
        self.creds = flow.credentials
        self._flow = None  # single-use: a new /authorize starts a fresh flow

        self.logger.info("OAuth callback successful, saving credentials")
        self._save_credentials()
        return True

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
        self.logger.info(f"Loading existing credentials from {self.token_file}")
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

        self.logger.info("Building Gmail API service")
        self.service = build("gmail", "v1", credentials=self.creds)
        return self.service
