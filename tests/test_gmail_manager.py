"""
Characterization tests for GmailManager against the HTTP-level Gmail fake.

These lock in current behavior (caching, hierarchy traversal, summary
parsing, bulk operations) before the Phase 1 batching rewrite. The
HttpMockSequence fake raises if the code makes more API requests than the
test provides responses for, so cache-hit assertions are structural.
"""

import pytest
from googleapiclient.errors import HttpError

from exceptions import NotFoundError
from tests.conftest import gmail_403, make_batch_response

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
        # DEFAULT_MAX_RETRIES = 3 -> 4 attempts, all failing
        manager = manager_factory([(503, {"error": {"message": "down"}})] * 4)
        with pytest.raises(HttpError):
            manager.get_message_details("m1")


class TestRateLimit403:
    """Gmail reports an exhausted per-user quota as a 403 with reason
    rateLimitExceeded, not as a 429. Google's guidance is to back off and
    retry it, like a 429. Other 403s (no permission) must still fail at once."""

    def test_rate_limit_403_is_retried(self, manager_factory, no_retry_sleep):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, gmail_403("rateLimitExceeded")),
                (200, {"messages": [{"id": "m1"}]}),
            ]
        )
        messages = manager.get_label_messages("Media Archive")
        assert [m["id"] for m in messages] == ["m1"]

    def test_rate_limit_403_with_error_info_details_is_retried(
        self, manager_factory, no_retry_sleep
    ):
        # Fails if only the `errors` list is read, or RATE_LIMIT_EXCEEDED is
        # not a rate-limit reason. The `errors` reason here is a generic one,
        # so the google.rpc `details` list is the only place the rate limit
        # shows.
        body = gmail_403("forbidden")
        body["error"]["details"] = [
            {
                "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                "reason": "RATE_LIMIT_EXCEEDED",
                "domain": "googleapis.com",
            }
        ]
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, body),
                (200, {"messages": [{"id": "m1"}]}),
            ]
        )
        messages = manager.get_label_messages("Media Archive")
        assert [m["id"] for m in messages] == ["m1"]

    def test_rate_limit_403_with_reasonless_details_is_retried(
        self, manager_factory, no_retry_sleep
    ):
        # Fails if only error_details is read. A `details` list with no
        # ErrorInfo (here a Help link) hides the `errors` reason from it.
        body = gmail_403("rateLimitExceeded")
        body["error"]["details"] = [
            {
                "@type": "type.googleapis.com/google.rpc.Help",
                "links": [{"url": "https://developers.google.com/gmail"}],
            }
        ]
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, body),
                (200, {"messages": [{"id": "m1"}]}),
            ]
        )
        messages = manager.get_label_messages("Media Archive")
        assert [m["id"] for m in messages] == ["m1"]

    def test_malformed_reason_does_not_hide_the_rate_limit(
        self, manager_factory, no_retry_sleep
    ):
        # Fails if a non-string `reason` raises TypeError while the reasons
        # are collected, which replaces the 403 with a crash and stops the
        # valid rateLimitExceeded beside it from being retried.
        body = gmail_403("rateLimitExceeded")
        body["error"]["details"] = [{"reason": ["not", "a", "string"]}]
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, body),
                (200, {"messages": [{"id": "m1"}]}),
            ]
        )
        messages = manager.get_label_messages("Media Archive")
        assert [m["id"] for m in messages] == ["m1"]

    def test_permission_403_is_not_retried(self, manager_factory, no_retry_sleep):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, gmail_403("insufficientPermissions")),
                (200, {"messages": [{"id": "m1"}]}),
            ]
        )
        with pytest.raises(HttpError):
            manager.get_label_messages("Media Archive")


class TestSingleModify:
    def test_mark_as_read_success_invalidates_summary_cache(self, manager_factory):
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

        # Returns None: success is "did not raise" (KI-01). A return value
        # that could only ever be True told the caller nothing.
        assert manager.mark_as_read("m1") is None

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


class TestKI01ModifyFailuresPropagate:
    """KI-01 — a single-message modification must never report success when
    Gmail rejected it, and a transient rejection must reach the retry
    decorator instead of being swallowed inside _modify_message."""

    def test_mark_as_read_retries_transient_error(
        self, manager_factory_with_http, no_retry_sleep
    ):
        # Fails if the 503 is swallowed inside _modify_message: the retry
        # decorator never sees it, only one request is made, and the canned
        # 200 goes unused.
        manager, http = manager_factory_with_http(
            [
                (503, {"error": {"message": "backend error"}}),
                (200, {"id": "m1"}),
            ]
        )
        manager.mark_as_read("m1")
        assert len(http.request_sequence) == 2

    def test_mark_as_read_raises_after_persistent_failure(
        self, manager_factory, no_retry_sleep
    ):
        # Fails if a persistent failure returns instead of raising, which is
        # what let the route answer {"success": true} for a rejected write.
        manager = manager_factory([(503, {"error": {"message": "down"}})] * 4)
        with pytest.raises(HttpError):
            manager.mark_as_read("m1")

    def test_add_label_raises_when_label_missing(self, manager_factory):
        # Fails if an unresolvable label name returns quietly instead of
        # raising: the route then reports success for a label it never added.
        manager = manager_factory([(200, LABELS_RESPONSE)])
        with pytest.raises(NotFoundError):
            manager.add_label("m1", "No Such Label")

    def test_remove_label_raises_when_label_missing(self, manager_factory):
        # Same failure condition as add_label, on the removal path.
        manager = manager_factory([(200, LABELS_RESPONSE)])
        with pytest.raises(NotFoundError):
            manager.remove_label("m1", "No Such Label")

    def test_failed_modify_drops_that_messages_cache(
        self, manager_factory_with_http, no_retry_sleep
    ):
        # A failed write leaves the message's true state unknown (Gmail may
        # have applied it before the error). Fails if the stale summary
        # survives: the final summaries call would then be served from cache
        # and make no request, leaving the count at 6.
        summary_batch = make_batch_response(
            [("m1", 200, metadata_message("m1", "S", "a@b.com", "", ["UNREAD"]))]
        )
        manager, http = manager_factory_with_http(
            [(200, LABELS_RESPONSE), summary_batch]
            + [(503, {"error": {"message": "down"}})] * 4
            + [summary_batch]
        )
        manager.get_labels()
        manager.get_message_summaries([{"id": "m1"}])
        with pytest.raises(HttpError):
            manager.mark_as_read("m1")
        manager.get_message_summaries([{"id": "m1"}])
        assert len(http.request_sequence) == 7

    def test_definitive_rejection_keeps_the_shared_label_counts(
        self, manager_factory_with_http, no_retry_sleep
    ):
        # F-05/F-08: a 400 is Gmail refusing outright, so no label's counts
        # changed and evicting them all would only amplify refetches. Fails
        # if the label-details cache is cleared on this path — the final
        # get_label_counts would re-fetch and push the count past 3.
        # (A 4xx is not retried, so the modify costs exactly one request.)
        manager, http = manager_factory_with_http(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 5, "messagesUnread": 2},
                        )
                    ]
                ),
                (400, {"error": {"message": "invalid id"}}),
            ]
        )
        manager.get_labels()
        manager.get_label_counts("Media Archive/Tech")
        with pytest.raises(HttpError):
            manager.mark_as_read("m1")
        manager.get_label_counts("Media Archive/Tech")
        assert len(http.request_sequence) == 3

    def test_request_timeout_clears_the_shared_label_counts(
        self, manager_factory_with_http, no_retry_sleep
    ):
        # F-17: 408 is the ambiguous case wearing a client-error status code
        # — the request timed out, so the write may still have landed. Fails
        # if 408 is lumped in with the definitive 4xx rejections: the final
        # get_label_counts would then be a cache hit and stop the count at 3.
        counts = make_batch_response(
            [
                (
                    "Label_2",
                    200,
                    {"id": "Label_2", "messagesTotal": 5, "messagesUnread": 2},
                )
            ]
        )
        manager, http = manager_factory_with_http(
            [
                (200, LABELS_RESPONSE),
                counts,
                (408, {"error": {"message": "request timeout"}}),
                counts,
            ]
        )
        manager.get_labels()
        manager.get_label_counts("Media Archive/Tech")
        with pytest.raises(HttpError):
            manager.mark_as_read("m1")
        manager.get_label_counts("Media Archive/Tech")
        assert len(http.request_sequence) == 4

    def test_ambiguous_failure_clears_the_shared_label_counts(
        self, manager_factory_with_http, no_retry_sleep
    ):
        # F-08: a 5xx can arrive after Gmail already applied the change, so
        # the counts may genuinely be stale and must not be served from
        # cache. Fails if they are kept — the final get_label_counts would
        # then be a cache hit and stop the count at 6.
        manager, http = manager_factory_with_http(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 5, "messagesUnread": 2},
                        )
                    ]
                ),
            ]
            + [(503, {"error": {"message": "down"}})] * 4
            + [
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 5, "messagesUnread": 2},
                        )
                    ]
                )
            ]
        )
        manager.get_labels()
        manager.get_label_counts("Media Archive/Tech")
        with pytest.raises(HttpError):
            manager.mark_as_read("m1")
        manager.get_label_counts("Media Archive/Tech")
        assert len(http.request_sequence) == 7


class TestKI04MessageStatus:
    """KI-04 — the status lookup must answer from one fetch, and a failed
    lookup must raise rather than report "read, not saved"."""

    def test_fetches_labels_once(self, manager_factory_with_http):
        # Fails if the status path makes a second messages.get. The old route
        # called _get_message_labels once per field, so the two answers could
        # come from different snapshots; only two responses are canned here,
        # so a third request raises.
        manager, http = manager_factory_with_http(
            [
                (200, LABELS_RESPONSE),
                (200, {"id": "m1", "labelIds": ["UNREAD", "Label_2"]}),
            ]
        )
        manager.get_labels()
        status = manager.get_message_status("m1", "Media Archive/Tech")
        assert status == {"is_read": False, "has_read_later": True}
        assert len(http.request_sequence) == 2

    def test_reports_read_and_unlabelled_message(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (200, {"id": "m1", "labelIds": ["INBOX"]}),
            ]
        )
        manager.get_labels()
        assert manager.get_message_status("m1", "Media Archive/Tech") == {
            "is_read": True,
            "has_read_later": False,
        }

    def test_raises_after_persistent_failure(self, manager_factory, no_retry_sleep):
        # Fails if a failed lookup returns {"is_read": True,
        # "has_read_later": False} — indistinguishable from a real answer,
        # which is the whole of KI-04.
        manager = manager_factory(
            [(200, LABELS_RESPONSE)] + [(503, {"error": {"message": "down"}})] * 4
        )
        manager.get_labels()
        with pytest.raises(HttpError):
            manager.get_message_status("m1", "Media Archive/Tech")


class TestKI02ListingFailuresPropagate:
    """KI-02 — a failure to list a label's messages must not render as an
    empty folder, which is indistinguishable from a genuinely empty label."""

    def test_retries_transient_failure(self, manager_factory_with_http, no_retry_sleep):
        # Fails if the 503 is swallowed into []: the retry decorator never
        # sees it and the canned page of messages goes unused.
        manager, http = manager_factory_with_http(
            [
                (200, LABELS_RESPONSE),
                (503, {"error": {"message": "down"}}),
                (200, {"messages": [{"id": "m1"}]}),
            ]
        )
        messages = manager.get_label_messages("Media Archive/Tech")
        assert [m["id"] for m in messages] == ["m1"]
        assert len(http.request_sequence) == 3

    def test_raises_after_persistent_failure(self, manager_factory, no_retry_sleep):
        # Fails if a persistent failure returns [] — the hierarchy page then
        # says "No folders or emails at this level" for a label full of mail.
        manager = manager_factory(
            [(200, LABELS_RESPONSE)] + [(503, {"error": {"message": "down"}})] * 4
        )
        with pytest.raises(HttpError):
            manager.get_label_messages("Media Archive/Tech")

    def test_partial_walk_is_not_silently_truncated(
        self, manager_factory, no_retry_sleep
    ):
        # A failure halfway through the nextPageToken walk must raise, not
        # return the first page as if it were the whole label.
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (200, {"messages": [{"id": "m1"}], "nextPageToken": "tok"}),
            ]
            + [(503, {"error": {"message": "down"}})] * 4
        )
        with pytest.raises(HttpError):
            manager.get_label_messages("Media Archive/Tech")
