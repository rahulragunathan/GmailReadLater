"""
Characterization tests for GmailManager against the HTTP-level Gmail fake.

These lock in current behavior (caching, hierarchy traversal, summary
parsing, bulk operations) before the Phase 1 batching rewrite. The
HttpMockSequence fake raises if the code makes more API requests than the
test provides responses for, so cache-hit assertions are structural.
"""

from gmail_manager import GmailManager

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
