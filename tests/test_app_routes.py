"""Characterization tests for Flask routes using an injected fake manager."""

import html as html_lib
import re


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


def _iframe_attrs(html):
    """Parse the message-body iframe's attributes out of a rendered page."""
    match = re.search(r"<iframe\b([^>]*)>", html)
    assert match, "no <iframe> in the rendered message page"
    return dict(re.findall(r'([\w-]+)="([^"]*)"', match.group(1)))


def test_message_body_renders_in_a_sandboxed_iframe(fake_manager, client):
    # The body carries the double quotes that a real sanitized link always has.
    # A fixture without them passes even if the template used |safe, because
    # nothing would terminate the srcdoc attribute — and |safe is exactly the
    # mutation that would put email markup back in the app's own document.
    body = (
        "<style>.x{color:red}</style>"
        '<a href="https://x.test/" title="q">l</a>'
        '<img src="https://c.test/a.png" alt="pic">'
        "<p>Hello</p>"
    )
    fake_manager.message_details = {
        "19f1e5a424b98c43": {"id": "19f1e5a424b98c43", "subject": "Hi", "body": body}
    }
    html = client.get("/message/19f1e5a424b98c43").get_data(as_text=True)

    attrs = _iframe_attrs(html)
    assert attrs["id"] == "messageBody"
    assert attrs["title"], "the iframe needs an accessible name"

    # Exactly one iframe, and the body reachable only through its srcdoc.
    assert html.count("<iframe") == 1
    srcdoc = html_lib.unescape(attrs["srcdoc"])
    assert "<style>.x{color:red}</style>" in srcdoc
    assert '<a href="https://x.test/"' in srcdoc
    assert "<p>Hello</p>" in srcdoc
    assert "<style>" in srcdoc.split("<style>.x")[0], "preamble missing"

    # None of it may appear unescaped in the app's own document. With |safe the
    # first quote of href="…" would close srcdoc and spill the rest into the
    # parent DOM, which these assertions catch.
    for fragment in (
        "<style>.x{color:red}</style>",
        '<a href="https://x.test/"',
        "<p>Hello</p>",
    ):
        assert fragment not in html, fragment


def test_message_iframe_sandbox_tokens_are_exact(fake_manager, client):
    # Parse the token set rather than substring-searching the page: a search
    # for "allow-scripts" would also match unrelated text, and the exact set is
    # the security invariant. allow-same-origin is required (the parent reads
    # contentDocument to size the frame); allow-scripts must never appear.
    fake_manager.message_details = {
        "19f1e5a424b98c43": {"id": "19f1e5a424b98c43", "subject": "Hi", "body": ""}
    }
    html = client.get("/message/19f1e5a424b98c43").get_data(as_text=True)

    tokens = set(_iframe_attrs(html)["sandbox"].split())
    assert tokens == {
        "allow-same-origin",
        "allow-popups",
        "allow-popups-to-escape-sandbox",
    }


def test_message_page_loads_the_frame_sizing_script(fake_manager, client):
    fake_manager.message_details = {
        "19f1e5a424b98c43": {"id": "19f1e5a424b98c43", "subject": "Hi", "body": ""}
    }
    html = client.get("/message/19f1e5a424b98c43").get_data(as_text=True)
    sources = re.findall(r'<script[^>]*\bsrc="([^"]+)"', html)
    assert any(src.endswith("js/message-frame.js") for src in sources), sources


def test_srcdoc_preamble_carries_no_script():
    """The injected preamble must never contain executable script.

    It bypasses sanitize_html by construction — it is prepended after
    sanitization — so anything placed here reaches the browser verbatim. This
    is also the guard that stops the manual sandbox-verification fixture (a
    deliberate <script> used to prove the sandbox, not the sanitizer) from
    being committed by accident: with the fixture in place this test is red.
    """
    from app import MESSAGE_FRAME_PREAMBLE

    assert "<script" not in MESSAGE_FRAME_PREAMBLE.lower()
    assert "javascript:" not in MESSAGE_FRAME_PREAMBLE.lower()


def test_sign_out_button_is_title_case(app_module, fake_manager, client, monkeypatch):
    """The navbar sign-out control reads "Sign Out", matching the
    "Sign Out All Devices" button beside it.

    Fails if base.html renders the button label in sentence case.
    """
    owner = "owner@example.com"
    monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", owner)
    monkeypatch.setattr(app_module, "get_session_epoch", lambda: 5)
    with client.session_transaction() as session:
        session["authenticated_user"] = owner
        session["session_epoch"] = 5
    response = client.get("/")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert ">Sign Out</button>" in body
    assert ">Sign out</button>" not in body
