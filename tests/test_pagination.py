"""
Hierarchy pagination: the first MESSAGES_PER_PAGE summaries are rendered
server-side; further chunks come from the fragment endpoint and are
appended by the infinite-scroll JS.
"""

from config import Config


def make_summary(mid, subject="Subject", unread=False):
    return {
        "id": mid,
        "subject": subject,
        "sender": "Jane <jane@example.com>",
        "sender_name": "Jane",
        "sender_email": "jane@example.com",
        "date": "Mon, 30 Dec 2024 10:15:00 -0800",
        "timestamp": 1735582500,
        "snippet": "snippet",
        "labels": [],
        "labelIds": ["UNREAD"] if unread else [],
        "is_unread": unread,
    }


def test_messages_per_page_default_is_100():
    assert Config.MESSAGES_PER_PAGE == 100


def test_hierarchy_renders_first_page_only(
    app_module, fake_manager, client, monkeypatch
):
    monkeypatch.setattr(app_module.Config, "MESSAGES_PER_PAGE", 2, raising=False)
    fake_manager.messages = [{"id": f"m{i}"} for i in range(5)]
    fake_manager.summaries = [make_summary("m0", unread=True), make_summary("m1")]

    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 200
    body = response.get_data(as_text=True)

    # Only the first page of summaries was fetched
    assert ("get_message_summaries", 2) in fake_manager.calls
    # Header carries the full total for the JS count bookkeeping
    assert 'data-total="5"' in body
    assert "5 Emails" in body
    # Sentinel present with the next offset
    assert 'id="loadMoreSentinel"' in body
    assert 'data-next-offset="2"' in body


def test_hierarchy_no_sentinel_when_single_page(fake_manager, client):
    fake_manager.messages = [{"id": "m0"}]
    fake_manager.summaries = [make_summary("m0")]

    body = client.get("/hierarchy/Media%20Archive").get_data(as_text=True)
    assert "loadMoreSentinel" not in body
    assert "1 Email" in body


def test_paginated_header_uses_label_counts_for_unread(
    app_module, fake_manager, client, monkeypatch
):
    monkeypatch.setattr(app_module.Config, "MESSAGES_PER_PAGE", 1, raising=False)
    fake_manager.messages = [{"id": "m0"}, {"id": "m1"}]
    fake_manager.summaries = [make_summary("m0", unread=False)]
    fake_manager.label_counts = {"messagesTotal": 2, "messagesUnread": 2}

    body = client.get("/hierarchy/Media%20Archive").get_data(as_text=True)
    assert "(2 Unread)" in body


def test_fragment_endpoint_returns_cards_and_paging_info(
    app_module, fake_manager, client, monkeypatch
):
    monkeypatch.setattr(app_module.Config, "MESSAGES_PER_PAGE", 2, raising=False)
    fake_manager.messages = [{"id": f"m{i}"} for i in range(5)]
    fake_manager.summaries = [
        make_summary("m2", subject="ChunkTwoSubject"),
        make_summary("m3"),
    ]

    response = client.get("/api/hierarchy/Media%20Archive/messages?offset=2")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True

    data = payload["data"]
    assert "ChunkTwoSubject" in data["html"]
    assert "message-card" in data["html"]
    assert data["next_offset"] == 4
    assert data["has_more"] is True
    assert ("get_message_summaries", 2) in fake_manager.calls


def test_fragment_endpoint_last_page(app_module, fake_manager, client, monkeypatch):
    monkeypatch.setattr(app_module.Config, "MESSAGES_PER_PAGE", 2, raising=False)
    fake_manager.messages = [{"id": f"m{i}"} for i in range(5)]
    fake_manager.summaries = [make_summary("m4")]

    data = client.get("/api/hierarchy/Media%20Archive/messages?offset=4").get_json()[
        "data"
    ]
    assert data["has_more"] is False
    assert data["next_offset"] == 5
