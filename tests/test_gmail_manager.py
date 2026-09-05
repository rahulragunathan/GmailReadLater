"""
Characterization tests for GmailManager against the HTTP-level Gmail fake.

These lock in current behavior (caching, hierarchy traversal, summary
parsing, bulk operations) before the Phase 1 batching rewrite. The
HttpMockSequence fake raises if the code makes more API requests than the
test provides responses for, so cache-hit assertions are structural.
"""

import pytest

LABELS_RESPONSE = {
    "labels": [
        {"id": "Label_1", "name": "Media Archive", "type": "user"},
        {"id": "Label_2", "name": "Media Archive/Tech", "type": "user"},
        {"id": "Label_3", "name": "Media Archive/News", "type": "user"},
        {"id": "Label_4", "name": "Media Archive/Tech/Blogs", "type": "user"},
        {"id": "INBOX", "name": "INBOX", "type": "system"},
    ]
}


def metadata_message(msg_id, subject, sender, date, label_ids, snippet=""):
    return {
        "id": msg_id,
        "snippet": snippet,
        "labelIds": label_ids,
        "payload": {
            "headers": [
                {"name": "Subject", "value": subject},
                {"name": "From", "value": sender},
                {"name": "Date", "value": date},
            ]
        },
    }


class TestGetLabels:
    def test_second_call_served_from_cache(self, manager_factory):
        # Only ONE response provided: a second HTTP request would raise.
        manager = manager_factory([(200, LABELS_RESPONSE)])
        first = manager.get_labels()
        second = manager.get_labels()
        assert first == second
        assert len(first) == 5

    def test_get_label_id(self, manager_factory):
        manager = manager_factory([(200, LABELS_RESPONSE)])
        assert manager.get_label_id("Media Archive/Tech") == "Label_2"
        assert manager.get_label_id("Nonexistent") is None


class TestGetLabelMessages:
    def test_paginates_until_no_token(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (
                    200,
                    {
                        "messages": [{"id": "m1"}, {"id": "m2"}],
                        "nextPageToken": "tok",
                    },
                ),
                (200, {"messages": [{"id": "m3"}]}),
            ]
        )
        messages = manager.get_label_messages("Media Archive/Tech")
        assert [m["id"] for m in messages] == ["m1", "m2", "m3"]

    def test_unknown_label_returns_empty(self, manager_factory):
        manager = manager_factory([(200, LABELS_RESPONSE)])
        assert manager.get_label_messages("Nope") == []


class TestGetMessageDetailsRetry:
    """A transient failure on the full-message fetch must be retried by the
    @retry_with_backoff decorator (previously an internal catch-all swallowed
    the error and returned {}, so the decorator never saw it and the message
    page rendered a broken empty shell)."""

    def test_retries_transient_error_then_succeeds(
        self, manager_factory, no_retry_sleep
    ):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),  # warms the label-name cache
                (503, {"error": {"message": "backend error"}}),
                (200, metadata_message("m1", "Hello", "a@b.com", "", [])),
            ]
        )
        manager.get_labels()
        result = manager.get_message_details("m1")
        assert result["id"] == "m1"
        assert result["subject"] == "Hello"

    def test_raises_after_persistent_failure(self, manager_factory, no_retry_sleep):
        from googleapiclient.errors import HttpError

        # DEFAULT_MAX_RETRIES = 3 -> 4 attempts, all failing
        manager = manager_factory([(503, {"error": {"message": "down"}})] * 4)
        with pytest.raises(HttpError):
            manager.get_message_details("m1")


class TestSingleModify:
    def test_mark_as_read_success_invalidates_summary_cache(self, manager_factory):
        from tests.conftest import make_batch_response

        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "m1",
                            200,
                            metadata_message("m1", "S", "a@b.com", "", ["UNREAD"]),
                        )
                    ]
                ),
                (200, {"id": "m1"}),  # modify response
                make_batch_response(
                    [("m1", 200, metadata_message("m1", "S", "a@b.com", "", []))]
                ),
            ]
        )
        manager.get_labels()
        assert manager.get_message_summaries([{"id": "m1"}])[0]["is_unread"] is True

        assert manager.mark_as_read("m1") is True

        # Summary cache was invalidated: this triggers a real re-fetch
        refreshed = manager.get_message_summaries([{"id": "m1"}])
        assert refreshed[0]["is_unread"] is False


class TestPublicSignatures:
    """The parameter names and annotations callers rely on.

    `get_message_summaries` takes Gmail message resources, not bare ids —
    every caller passes the list straight from `messages.list`, and the body
    subscripts `msg["id"]`. The annotation said `List[str]`, which promised a
    caller they could pass ids and would earn them a `TypeError: string
    indices must be integers`. Pinned here because an annotation cannot fail
    at runtime, so nothing else would catch it drifting back.
    """

    def test_get_message_summaries_takes_message_dicts(self):
        import inspect
        import typing

        from gmail_manager import GmailManager

        sig = inspect.signature(GmailManager.get_message_summaries)
        params = list(sig.parameters)
        assert params == ["self", "messages"]

        hints = typing.get_type_hints(GmailManager.get_message_summaries)
        assert hints["messages"] == typing.List[typing.Dict]
