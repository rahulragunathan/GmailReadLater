import os
import pickle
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

    def authenticate(self):
        if os.path.exists(self.token_file):
            self.logger.info(f"Loading existing credentials from {self.token_file}")
            with open(self.token_file, "rb") as token:
                self.creds = pickle.load(token)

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
            with open(self.token_file, "wb") as token:
                pickle.dump(self.creds, token)

        self.logger.info("Building Gmail API service")
        self.service = build("gmail", "v1", credentials=self.creds)
        return self.service

    def get_service(self):
        if not self.service:
            self.authenticate()
        return self.service
