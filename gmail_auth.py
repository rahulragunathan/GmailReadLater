import json
import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from logger import AppLogger

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]


class GmailAuthenticator:
    def __init__(self, credentials_file="credentials.json", token_file="token.json"):
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.creds = None
        self.service = None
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

    def authenticate(self):
        self.logger.info(f"Loading existing credentials from {self.token_file}")
        self.creds = self._load_credentials()

        if not self.creds or not self.creds.valid:
            if self.creds and self.creds.expired and self.creds.refresh_token:
                self.logger.info("Refreshing expired credentials")
                self.creds.refresh(Request())
            else:
                if not os.path.exists(self.credentials_file):
                    self.logger.error(
                        f"Credentials file '{self.credentials_file}' not found"
                    )
                    raise FileNotFoundError(
                        f"'{self.credentials_file}' not found. "
                        "Please download your OAuth 2.0 credentials from Google Cloud Console."
                    )
                self.logger.info("Initiating OAuth flow for new credentials")
                flow = InstalledAppFlow.from_client_secrets_file(
                    self.credentials_file, SCOPES
                )
                self.creds = flow.run_local_server(port=0)

            self.logger.info(f"Saving credentials to {self.token_file}")
            self._save_credentials()

        self.logger.info("Building Gmail API service")
        self.service = build("gmail", "v1", credentials=self.creds)
        return self.service

    def get_service(self):
        if not self.service:
            self.authenticate()
        return self.service
