"""
Shared pytest fixtures for the Gmail Read Later App test suite.

The Gmail API is faked at the HTTP boundary using
googleapiclient.http.HttpMockSequence, so tests exercise the real client
library code paths (request building, URL construction, response parsing)
against canned JSON responses. No network access occurs: the service is
built from the discovery document bundled with google-api-python-client
(static_discovery=True).
"""

import json

import pytest
from googleapiclient.discovery import build
from googleapiclient.http import HttpMockSequence

from gmail_manager import GmailManager

BATCH_BOUNDARY = "batch_test_boundary"


def make_batch_response(parts):
    """
    Build a multipart/mixed batch-endpoint response for HttpMockSequence.

    Args:
        parts: List of (request_id, status_code, body_dict). request_id must
            match the request_id used when adding the request to the batch.

    Returns:
        (status_dict, body_str) tuple usable in make_gmail_service via
        pre-encoded passthrough (see make_gmail_service's `raw` handling).
    """
    segments = []
    for request_id, status, body in parts:
        reason = "OK" if int(status) == 200 else "ERROR"
        # Inner format must match googleapiclient's _deserialize_response:
        # status line ends with \n; inner headers separated from the JSON
        # body by \r\n\r\n. Content-ID must be "<base + id>" (the library
        # splits on " + " and ignores the base).
        segments.append(
            f"--{BATCH_BOUNDARY}\n"
            f"Content-Type: application/http\n"
            f"Content-ID: <response + {request_id}>\n"
            f"\n"
            f"HTTP/1.1 {status} {reason}\n"
            f"Content-Type: application/json; charset=UTF-8\r\n"
            f"\r\n"
            f"{json.dumps(body)}\n"
        )
    segments.append(f"--{BATCH_BOUNDARY}--")
    return (
        {
            "status": "200",
            "content-type": f"multipart/mixed; boundary={BATCH_BOUNDARY}",
        },
        "\n".join(segments),
    )


def make_gmail_service(responses):
    """
    Build a real Gmail service object backed by canned HTTP responses.

    Args:
        responses: List consumed in order, one entry per API request the code
            under test is expected to make. Each entry is either
            (status_code, body_dict) for a plain JSON response, or a
            pre-encoded (headers_dict, body_str) tuple as produced by
            make_batch_response(). A request beyond the end of the list
            raises, which doubles as an assertion that no unexpected API
            calls happen (e.g. cache hits).

    Returns:
        googleapiclient service object for gmail v1
    """
    entries = []
    for first, second in responses:
        if isinstance(first, dict):
            entries.append((first, second))
        else:
            entries.append(({"status": str(first)}, json.dumps(second)))
    http = HttpMockSequence(entries)
    return build("gmail", "v1", http=http, static_discovery=True)


@pytest.fixture
def manager_factory():
    """Build a GmailManager wired to canned HTTP responses."""

    def _make(responses, **kwargs):
        return GmailManager(make_gmail_service(responses), **kwargs)

    return _make


@pytest.fixture
def no_retry_sleep(monkeypatch):
    """Disable the retry backoff sleep so failure-path tests run instantly."""
    import gmail_manager as gm

    monkeypatch.setattr(gm.time, "sleep", lambda _s: None)


class FakeGmailManager:
    """
    In-memory stand-in for GmailManager used by Flask route tests.

    Route tests verify HTTP-layer behavior (status codes, response shape,
    template rendering), not Gmail logic, so they don't need the HTTP-level
    fake. Attributes are plain data configured per test.
    """

    def __init__(self):
        self.children = []
        self.messages = []
        self.summaries = []
        self.message_details = {}
        self.label_counts = None
        self.calls = []

    def get_label_counts(self, label_name):
        self.calls.append(("get_label_counts", label_name))
        return self.label_counts

    def get_immediate_children(self, label_path):
        self.calls.append(("get_immediate_children", label_path))
        return self.children

    def get_label_messages(self, label_name, recursive=False, max_results=None):
        self.calls.append(("get_label_messages", label_name))
        return self.messages

    def get_message_summaries(self, message_ids):
        self.calls.append(("get_message_summaries", len(message_ids)))
        return self.summaries

    def get_message_details(self, message_id, use_cache=True):
        self.calls.append(("get_message_details", message_id))
        return self.message_details.get(message_id, {})

    def check_message_read_status(self, message_id):
        return False

    def check_message_has_label(self, message_id, label_name):
        return False

    def mark_as_read(self, message_id):
        self.calls.append(("mark_as_read", message_id))
        return True

    def bulk_modify(self, message_ids, add_label_ids=None, remove_label_ids=None):
        self.calls.append(("bulk_modify", tuple(message_ids)))
        return {mid: True for mid in message_ids}

    def bulk_add_label(self, message_ids, label_name):
        self.calls.append(("bulk_add_label", tuple(message_ids), label_name))
        return {mid: True for mid in message_ids}

    def bulk_remove_label(self, message_ids, label_name):
        self.calls.append(("bulk_remove_label", tuple(message_ids), label_name))
        return {mid: True for mid in message_ids}

    def bulk_delete_messages(self, message_ids):
        self.calls.append(("bulk_delete_messages", tuple(message_ids)))
        return {mid: True for mid in message_ids}


@pytest.fixture
def app_module():
    """Import the Flask app module with test-safe settings."""
    import app as app_mod

    app_mod.app.config["TESTING"] = True
    app_mod.app.config["WTF_CSRF_ENABLED"] = False
    return app_mod


@pytest.fixture
def fake_manager(app_module, monkeypatch):
    """Inject a FakeGmailManager so routes skip real Gmail initialization."""
    fake = FakeGmailManager()
    monkeypatch.setattr(app_module, "service", object())
    monkeypatch.setattr(app_module, "gmail_manager", fake)
    return fake


@pytest.fixture
def client(app_module):
    """Flask test client."""
    return app_module.app.test_client()
