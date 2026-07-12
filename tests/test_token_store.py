"""
Token storage abstraction: local file for dev, GCS object on Cloud Run
(the container filesystem is ephemeral; a refreshed OAuth token must
survive restarts and scale-to-zero).
"""

import json

import pytest

from config import Config
from token_store import GcsTokenStore, LocalFileTokenStore, make_token_store


class TestLocalFileTokenStore:
    def test_load_missing_returns_none(self, tmp_path):
        store = LocalFileTokenStore(str(tmp_path / "token.json"))
        assert store.load() is None

    def test_round_trip(self, tmp_path):
        store = LocalFileTokenStore(str(tmp_path / "token.json"))
        store.save('{"token": "abc"}')
        assert json.loads(store.load()) == {"token": "abc"}


class FakeBlob:
    def __init__(self):
        self.content = None

    def exists(self):
        return self.content is not None

    def download_as_text(self):
        return self.content

    def upload_from_string(self, data, content_type=None):
        self.content = data


class FakeBucket:
    def __init__(self, exists=True):
        self.blobs = {}
        self._exists = exists

    def exists(self):
        return self._exists

    def blob(self, name):
        return self.blobs.setdefault(name, FakeBlob())


class FakeGcsClient:
    def __init__(self, bucket_exists=True):
        self.buckets = {}
        self._bucket_exists = bucket_exists

    def bucket(self, name):
        return self.buckets.setdefault(name, FakeBucket(exists=self._bucket_exists))


class TestGcsTokenStore:
    def test_load_missing_returns_none(self):
        store = GcsTokenStore("bucket", client=FakeGcsClient())
        assert store.load() is None

    def test_round_trip(self):
        client = FakeGcsClient()
        store = GcsTokenStore("bucket", client=client)
        store.save('{"token": "abc"}')
        assert json.loads(store.load()) == {"token": "abc"}
        # Stored under the expected object name
        assert "token.json" in client.buckets["bucket"].blobs

    def test_missing_bucket_fails_with_named_error(self):
        store = GcsTokenStore(
            "typoed-bucket", client=FakeGcsClient(bucket_exists=False)
        )
        with pytest.raises(RuntimeError, match="typoed-bucket"):
            store.load()


class TestMakeTokenStore:
    def test_local_file_store_by_default(self, monkeypatch):
        monkeypatch.setattr(Config, "TOKEN_GCS_BUCKET", None)
        store = make_token_store()
        assert isinstance(store, LocalFileTokenStore)

    def test_gcs_store_when_bucket_configured(self, monkeypatch):
        monkeypatch.setattr(Config, "TOKEN_GCS_BUCKET", "my-bucket")
        store = make_token_store()
        assert isinstance(store, GcsTokenStore)


class TestMakeEpochStore:
    def test_local_file_store_by_default(self, monkeypatch):
        from token_store import make_epoch_store

        monkeypatch.setattr(Config, "TOKEN_GCS_BUCKET", None)
        assert isinstance(make_epoch_store(), LocalFileTokenStore)

    def test_gcs_store_uses_distinct_blob(self, monkeypatch):
        from token_store import make_epoch_store

        monkeypatch.setattr(Config, "TOKEN_GCS_BUCKET", "my-bucket")
        store = make_epoch_store()
        assert isinstance(store, GcsTokenStore)
        # Separate object from the token so the epoch has its own state
        assert store._blob_name == "session-epoch"
