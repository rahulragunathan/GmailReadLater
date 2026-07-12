"""
OAuth token storage backends.

The refreshed OAuth token must survive restarts. Locally that's a file;
on Cloud Run the container filesystem is ephemeral (and scale-to-zero
discards it), so the token lives in a GCS object instead. Both backends
store the token's JSON string; GmailAuthenticator does the (de)serializing.

Selection is environment-driven via make_token_store(): TOKEN_GCS_BUCKET
set -> GCS, otherwise the local file at TOKEN_FILE.
"""

import os

from config import Config


class LocalFileTokenStore:
    """Token persisted as a local JSON file (development default)."""

    def __init__(self, path: str):
        self.path = path

    def load(self) -> str | None:
        """Return the stored token JSON, or None if absent."""
        if not os.path.exists(self.path):
            return None
        with open(self.path, "r") as fh:
            return fh.read()

    def save(self, data: str):
        """Persist the token JSON."""
        with open(self.path, "w") as fh:
            fh.write(data)

    def __repr__(self):
        return f"LocalFileTokenStore({self.path!r})"


class GcsTokenStore:
    """Token persisted as a GCS object (Cloud Run deployment)."""

    def __init__(self, bucket_name: str, blob_name: str = "token.json", client=None):
        self._bucket_name = bucket_name
        self._blob_name = blob_name
        self._client = client
        self._bucket_checked = False

    def _blob(self):
        if self._client is None:
            # Imported lazily: google-cloud-storage is only needed when a
            # bucket is configured (Cloud Run), not for local development
            from google.cloud import storage

            self._client = storage.Client()
        bucket = self._client.bucket(self._bucket_name)
        # Fail fast (once) on a missing/misnamed bucket, so a TOKEN_GCS_BUCKET
        # typo surfaces as a named error rather than a late, opaque NotFound.
        if not self._bucket_checked:
            if not bucket.exists():
                raise RuntimeError(
                    f"Token bucket '{self._bucket_name}' does not exist "
                    f"(check the TOKEN_GCS_BUCKET setting)."
                )
            self._bucket_checked = True
        return bucket.blob(self._blob_name)

    def load(self) -> str | None:
        """Return the stored token JSON, or None if the object is absent."""
        blob = self._blob()
        if not blob.exists():
            return None
        return blob.download_as_text()

    def save(self, data: str):
        """Persist the token JSON."""
        self._blob().upload_from_string(data, content_type="application/json")

    def __repr__(self):
        return f"GcsTokenStore(gs://{self._bucket_name}/{self._blob_name})"


def make_token_store():
    """Build the token store selected by configuration."""
    if Config.TOKEN_GCS_BUCKET:
        return GcsTokenStore(Config.TOKEN_GCS_BUCKET)
    return LocalFileTokenStore(Config.TOKEN_FILE)


def make_epoch_store():
    """Build the store holding the session epoch (a small integer used to
    invalidate all sessions on 'sign out everywhere'). Uses the same backend
    as the token — a separate GCS object on Cloud Run, or a sibling file
    locally — so the epoch survives restarts/scale-to-zero."""
    if Config.TOKEN_GCS_BUCKET:
        return GcsTokenStore(Config.TOKEN_GCS_BUCKET, blob_name="session-epoch")
    epoch_dir = os.path.dirname(Config.TOKEN_FILE) or "."
    return LocalFileTokenStore(os.path.join(epoch_dir, "session_epoch"))
