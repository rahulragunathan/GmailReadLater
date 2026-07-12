"""Characterization tests for Flask routes using an injected fake manager."""


def test_index_redirects_to_authorize_when_auth_needed(app_module, client, monkeypatch):
    monkeypatch.setattr(app_module, "service", None)
    monkeypatch.setattr(app_module, "gmail_manager", None)
    monkeypatch.setattr(app_module.authenticator, "needs_authorization", lambda: True)
    response = client.get("/")
    assert response.status_code == 302
    assert "/authorize" in response.headers["Location"]


def test_index_renders_when_authenticated(fake_manager, client):
    response = client.get("/")
    assert response.status_code == 200


def test_hierarchy_renders_children_and_messages(fake_manager, client):
    fake_manager.children = [
        {
            "id": "Label_2",
            "name": "Media Archive/Tech",
            "short_name": "Tech",
            "message_count": 2,
            "unread_count": 1,
            "subfolder_count": 0,
        }
    ]
    fake_manager.messages = [{"id": "m1"}]
    fake_manager.summaries = [
        {
            "id": "m1",
            "subject": "A Newsletter",
            "sender": "Jane <jane@example.com>",
            "sender_name": "Jane",
            "sender_email": "jane@example.com",
            "date": "Mon, 30 Dec 2024 10:15:00 -0800",
            "timestamp": 1735582500,
            "snippet": "hello",
            "labels": [],
            "labelIds": [],
            "is_unread": True,
        }
    ]
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Tech" in body
    assert "A Newsletter" in body


def test_message_route_rejects_non_gmail_id(fake_manager, client):
    # Relative image URLs in email bodies (e.g. <img src="spacer.gif">)
    # resolve to /message/spacer.gif; Gmail ids are hex, so a non-hex id is
    # rejected with a plain 404 and never reaches the Gmail API.
    response = client.get("/message/spacer.gif")
    assert response.status_code == 404
    assert not any(call[0] == "get_message_details" for call in fake_manager.calls)


def test_message_route_accepts_hex_id(fake_manager, client):
    fake_manager.message_details = {
        "19f1e5a424b98c43": {"id": "19f1e5a424b98c43", "subject": "Hi", "body": ""}
    }
    response = client.get("/message/19f1e5a424b98c43")
    assert response.status_code == 200


def test_message_status_api_returns_success_shape(fake_manager, client):
    response = client.get("/api/message/m1/status")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert "data" in payload


def test_bulk_mark_read_returns_summary(fake_manager, client):
    response = client.post("/api/bulk/mark-read", json={"message_ids": ["m1", "m2"]})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["success"] is True
    assert payload["data"]["summary"] == {"total": 2, "succeeded": 2, "failed": 0}
    assert payload["data"]["results"] == {"m1": True, "m2": True}


def test_bulk_endpoint_rejects_missing_ids(fake_manager, client):
    response = client.post("/api/bulk/mark-read", json={})
    assert response.status_code == 400
    payload = response.get_json()
    assert payload["success"] is False
