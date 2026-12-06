"""
Phase 1 TDD: Gmail API calls are batched instead of issued per item.

Message summaries and label details go through the Gmail batch HTTP
endpoint (one HTTP round-trip per chunk of requests); bulk label
modifications use the single-call batchModify API; bulk trash goes through
the batch endpoint. The HttpMockSequence fake raises on any HTTP request
beyond the provided responses, so "exactly one batch call" is structural.
"""

import gmail_manager as gm
from tests.conftest import gmail_403, make_batch_response

from tests.test_gmail_manager import LABELS_RESPONSE, metadata_message


class TestBatchedSummaries:
    def test_two_misses_fetched_in_one_batch_call(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "m1",
                            200,
                            metadata_message(
                                "m1",
                                "Newsletter #42",
                                "Jane <jane@example.com>",
                                "Mon, 30 Dec 2024 10:15:00 -0800",
                                ["UNREAD", "Label_2"],
                                snippet="Hello...",
                            ),
                        ),
                        (
                            "m2",
                            200,
                            metadata_message("m2", "Second", "bob@example.com", "", []),
                        ),
                    ]
                ),
            ]
        )
        manager.get_labels()  # pre-warm label-name cache

        summaries = manager.get_message_summaries([{"id": "m1"}, {"id": "m2"}])

        assert [s["id"] for s in summaries] == ["m1", "m2"]
        assert summaries[0]["subject"] == "Newsletter #42"
        assert summaries[0]["sender_email"] == "jane@example.com"
        assert summaries[0]["is_unread"] is True
        assert summaries[0]["labels"] == ["UNREAD", "Media Archive/Tech"]
        assert summaries[1]["subject"] == "Second"

    def test_cached_summaries_not_refetched(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [("m1", 200, metadata_message("m1", "S1", "a@b.com", "", []))]
                ),
                # Second batch only contains m2: refetching m1 would mismatch
                make_batch_response(
                    [("m2", 200, metadata_message("m2", "S2", "c@d.com", "", []))]
                ),
            ]
        )
        manager.get_labels()
        manager.get_message_summaries([{"id": "m1"}])

        summaries = manager.get_message_summaries([{"id": "m1"}, {"id": "m2"}])
        assert [s["subject"] for s in summaries] == ["S1", "S2"]

    def test_per_item_failure_yields_placeholder(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        ("m1", 200, metadata_message("m1", "Good", "a@b.com", "", [])),
                        ("m2", 404, {"error": {"code": 404, "message": "not found"}}),
                    ]
                ),
            ]
        )
        manager.get_labels()

        summaries = manager.get_message_summaries([{"id": "m1"}, {"id": "m2"}])

        assert summaries[0]["subject"] == "Good"
        assert summaries[1]["id"] == "m2"
        assert summaries[1]["subject"] == "Message not loaded — refresh to try again"

    def test_chunking_splits_into_multiple_batch_calls(
        self, manager_factory, monkeypatch
    ):
        monkeypatch.setattr(gm, "BATCH_CHUNK_SIZE", 2)
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        ("m1", 200, metadata_message("m1", "S1", "a@b.com", "", [])),
                        ("m2", 200, metadata_message("m2", "S2", "a@b.com", "", [])),
                    ]
                ),
                make_batch_response(
                    [("m3", 200, metadata_message("m3", "S3", "a@b.com", "", []))]
                ),
            ]
        )
        manager.get_labels()

        summaries = manager.get_message_summaries(
            [{"id": "m1"}, {"id": "m2"}, {"id": "m3"}]
        )
        assert [s["subject"] for s in summaries] == ["S1", "S2", "S3"]


class TestBatchedLabelDetails:
    def test_children_counts_fetched_in_one_batch_call(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 12, "messagesUnread": 3},
                        ),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 5, "messagesUnread": 0},
                        ),
                    ]
                ),
            ]
        )
        children = manager.get_immediate_children("Media Archive")

        assert [c["short_name"] for c in children] == ["News", "Tech"]
        news, tech = children
        assert news["message_count"] == 5
        assert tech["message_count"] == 12
        assert tech["unread_count"] == 3
        assert tech["subfolder_count"] == 1

    def test_cached_label_details_not_refetched(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 1, "messagesUnread": 0},
                        ),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 2, "messagesUnread": 0},
                        ),
                    ]
                ),
            ]
        )
        manager.get_immediate_children("Media Archive")
        # Second call must be fully served from cache (no HTTP left to consume)
        children = manager.get_immediate_children("Media Archive")
        assert [c["message_count"] for c in children] == [2, 1]

    def test_failed_label_detail_defaults_to_zero_counts(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        ("Label_2", 404, {"error": {"code": 404}}),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 5, "messagesUnread": 0},
                        ),
                    ]
                ),
            ]
        )
        children = manager.get_immediate_children("Media Archive")
        tech = next(c for c in children if c["short_name"] == "Tech")
        assert tech["message_count"] == 0
        assert tech["unread_count"] == 0


class TestBulkModify:
    def test_bulk_modify_issues_single_batchmodify_call(self, manager_factory):
        manager = manager_factory([(200, {})])  # batchModify returns empty body
        results = manager.bulk_modify(["m1", "m2", "m3"], remove_label_ids=["UNREAD"])
        assert results == {"m1": True, "m2": True, "m3": True}

    def test_bulk_modify_failure_marks_all_failed(
        self, manager_factory, no_retry_sleep
    ):
        # A systemic error (403) is not the one-bad-id case; all fail, and no
        # per-message fallback is attempted (only one response is provided).
        manager = manager_factory([(403, {"error": {"code": 403}})])
        results = manager.bulk_modify(["m1", "m2"], add_label_ids=["UNREAD"])
        assert results == {"m1": False, "m2": False}

    def test_bulk_modify_400_falls_back_to_per_message(
        self, manager_factory, no_retry_sleep
    ):
        # One stale/invalid id makes batchModify reject the whole batch (400).
        # We then retry per-message via the batch endpoint so the valid ids
        # still apply and only the bad id fails.
        manager = manager_factory(
            [
                (400, {"error": {"message": "Invalid id value"}}),  # batchModify
                make_batch_response(
                    [
                        ("m1", 200, {"id": "m1"}),
                        ("m2", 200, {"id": "m2"}),
                        ("bad", 400, {"error": {"message": "Invalid id value"}}),
                    ]
                ),
            ]
        )
        results = manager.bulk_modify(["m1", "m2", "bad"], remove_label_ids=["UNREAD"])
        assert results == {"m1": True, "m2": True, "bad": False}

    def test_bulk_modify_invalidates_caches_once(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 1, "messagesUnread": 1},
                        ),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 0, "messagesUnread": 0},
                        ),
                    ]
                ),
                (200, {}),  # batchModify
                # After invalidation, label details must be refetched:
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 1, "messagesUnread": 0},
                        ),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 0, "messagesUnread": 0},
                        ),
                    ]
                ),
            ]
        )
        manager.get_immediate_children("Media Archive")
        manager.bulk_modify(["m1"], remove_label_ids=["UNREAD"])
        children = manager.get_immediate_children("Media Archive")
        tech = next(c for c in children if c["short_name"] == "Tech")
        assert tech["unread_count"] == 0

    def test_bulk_add_label_resolves_name_to_id(self, manager_factory):
        manager = manager_factory([(200, LABELS_RESPONSE), (200, {})])
        results = manager.bulk_add_label(["m1"], "Media Archive/Tech")
        assert results == {"m1": True}

    def test_bulk_label_unknown_name_fails_all(self, manager_factory):
        manager = manager_factory([(200, LABELS_RESPONSE)])
        results = manager.bulk_remove_label(["m1", "m2"], "Nonexistent")
        assert results == {"m1": False, "m2": False}


class TestBulkDelete:
    def test_trash_via_single_batch_call(self, manager_factory):
        manager = manager_factory(
            [
                make_batch_response(
                    [
                        ("m1", 200, {"id": "m1"}),
                        ("m2", 200, {"id": "m2"}),
                    ]
                ),
            ]
        )
        results = manager.bulk_delete_messages(["m1", "m2"])
        assert results == {"m1": True, "m2": True}

    def test_per_item_trash_failure_reported(self, manager_factory):
        manager = manager_factory(
            [
                make_batch_response(
                    [
                        ("m1", 200, {"id": "m1"}),
                        ("m2", 404, {"error": {"code": 404}}),
                    ]
                ),
            ]
        )
        results = manager.bulk_delete_messages(["m1", "m2"])
        assert results == {"m1": True, "m2": False}


class TestBatchFailureDegradation:
    """A failed batch call must degrade per item, never fail the page."""

    def test_summaries_batch_failure_yields_placeholders(
        self, manager_factory, no_retry_sleep
    ):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, {"error": {"code": 403}}),  # whole batch call rejected
            ]
        )
        manager.get_labels()
        summaries = manager.get_message_summaries([{"id": "m1"}, {"id": "m2"}])
        assert [s["subject"] for s in summaries] == [
            "Message not loaded — refresh to try again",
            "Message not loaded — refresh to try again",
        ]

    def test_label_details_batch_failure_defaults_counts_to_zero(
        self, manager_factory, no_retry_sleep
    ):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                (403, {"error": {"code": 403}}),
            ]
        )
        children = manager.get_immediate_children("Media Archive")
        assert [c["short_name"] for c in children] == ["News", "Tech"]
        assert all(c["message_count"] == 0 for c in children)


class TestDuplicateIds:
    """Duplicate message IDs must not break batch requests (batch.add
    raises KeyError on a duplicate request_id)."""

    def test_summaries_with_duplicate_ids(self, manager_factory):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [("m1", 200, metadata_message("m1", "S1", "a@b.com", "", []))]
                ),
            ]
        )
        manager.get_labels()
        summaries = manager.get_message_summaries([{"id": "m1"}, {"id": "m1"}])
        assert [s["subject"] for s in summaries] == ["S1", "S1"]

    def test_bulk_delete_with_duplicate_ids(self, manager_factory):
        manager = manager_factory(
            [
                make_batch_response([("m1", 200, {"id": "m1"})]),
            ]
        )
        results = manager.bulk_delete_messages(["m1", "m1"])
        assert results == {"m1": True}


class TestBulkModifyFailureInvalidation:
    def test_failed_bulk_modify_still_clears_label_counts(
        self, manager_factory, no_retry_sleep
    ):
        """batchModify is not guaranteed atomic: after a failed call we must
        not keep serving cached label counts that may reflect pre-call state."""
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 1, "messagesUnread": 1},
                        ),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 0, "messagesUnread": 0},
                        ),
                    ]
                ),
                (403, {"error": {"code": 403}}),  # batchModify fails
                # Label counts must be refetched after the failed modify:
                make_batch_response(
                    [
                        (
                            "Label_2",
                            200,
                            {"id": "Label_2", "messagesTotal": 1, "messagesUnread": 0},
                        ),
                        (
                            "Label_3",
                            200,
                            {"id": "Label_3", "messagesTotal": 0, "messagesUnread": 0},
                        ),
                    ]
                ),
            ]
        )
        manager.get_immediate_children("Media Archive")
        results = manager.bulk_modify(["m1"], remove_label_ids=["UNREAD"])
        assert results == {"m1": False}
        children = manager.get_immediate_children("Media Archive")
        tech = next(c for c in children if c["short_name"] == "Tech")
        assert tech["unread_count"] == 0


class TestPerItemRetry:
    """Retryable per-item failures (5xx, rate limits) inside a batch are re-batched
    with backoff; non-retryable ones are not. Confirmed in production:
    Gmail's per-user concurrency cap 429s items in wide batches."""

    def test_default_chunk_size_stays_under_concurrency_cap(self, manager_factory):
        """11 misses must split into two batch calls (10 + 1) by default."""
        ids = [f"m{i}" for i in range(1, 12)]
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        (mid, 200, metadata_message(mid, f"S{mid}", "a@b.com", "", []))
                        for mid in ids[:10]
                    ]
                ),
                make_batch_response(
                    [("m11", 200, metadata_message("m11", "Sm11", "a@b.com", "", []))]
                ),
            ]
        )
        manager.get_labels()
        summaries = manager.get_message_summaries([{"id": mid} for mid in ids])
        assert [s["subject"] for s in summaries] == [f"S{mid}" for mid in ids]

    def test_429_item_is_rebatched_and_succeeds(self, manager_factory, no_retry_sleep):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response(
                    [
                        ("m1", 200, metadata_message("m1", "Good", "a@b.com", "", [])),
                        (
                            "m2",
                            429,
                            {"error": {"code": 429, "message": "concurrency"}},
                        ),
                    ]
                ),
                # Retry round contains only the failed item:
                make_batch_response(
                    [
                        (
                            "m2",
                            200,
                            metadata_message("m2", "Recovered", "a@b.com", "", []),
                        )
                    ]
                ),
            ]
        )
        manager.get_labels()
        summaries = manager.get_message_summaries([{"id": "m1"}, {"id": "m2"}])
        assert [s["subject"] for s in summaries] == ["Good", "Recovered"]

    def test_rate_limit_403_item_is_rebatched(self, manager_factory, no_retry_sleep):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response([("m1", 403, gmail_403("rateLimitExceeded"))]),
                make_batch_response(
                    [("m1", 200, metadata_message("m1", "Back", "a@b.com", "", []))]
                ),
            ]
        )
        manager.get_labels()
        summaries = manager.get_message_summaries([{"id": "m1"}])
        assert summaries[0]["subject"] == "Back"

    def test_retry_gives_up_after_max_retries(self, manager_factory, no_retry_sleep):
        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response([("m1", 429, {"error": {"code": 429}})]),
                make_batch_response([("m1", 429, {"error": {"code": 429}})]),
            ],
            max_retries=1,
        )
        manager.get_labels()
        summaries = manager.get_message_summaries([{"id": "m1"}])
        assert summaries[0]["subject"] == "Message not loaded — refresh to try again"

    def test_non_retryable_item_gets_single_attempt(self, manager_factory, monkeypatch):
        import gmail_manager as gm_mod

        manager = manager_factory(
            [
                (200, LABELS_RESPONSE),
                make_batch_response([("m1", 404, {"error": {"code": 404}})]),
            ]
        )
        manager.get_labels()

        calls = []
        original = gm_mod.GmailManager._execute_batch

        def counting(self, keyed_requests):
            calls.append(len(keyed_requests))
            return original(self, keyed_requests)

        monkeypatch.setattr(gm_mod.GmailManager, "_execute_batch", counting)
        summaries = manager.get_message_summaries([{"id": "m1"}])
        assert summaries[0]["subject"] == "Message not loaded — refresh to try again"
        assert calls == [1]  # exactly one batch attempt, no retry for 404


class TestBulkApiRoutes:
    def test_bulk_mark_read_uses_bulk_modify(self, fake_manager, client):
        response = client.post(
            "/api/bulk/mark-read", json={"message_ids": ["m1", "m2"]}
        )
        assert response.status_code == 200
        payload = response.get_json()
        assert payload["data"]["summary"]["succeeded"] == 2
        assert ("bulk_modify", ("m1", "m2")) in fake_manager.calls

    def test_bulk_delete_uses_batch_trash(self, fake_manager, client):
        response = client.post("/api/bulk/delete", json={"message_ids": ["m1"]})
        assert response.status_code == 200
        assert ("bulk_delete_messages", ("m1",)) in fake_manager.calls
