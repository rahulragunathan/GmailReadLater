"""Characterization tests for Flask routes using an injected fake manager."""

import errno
import html as html_lib
import http.client
import re

import google.auth.exceptions
import httplib2

import pytest

from tests.conftest import gmail_403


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


def gmail_http_error(status=503, message="backend error", reason=None):
    """A real googleapiclient HttpError, as a live Gmail outage would raise.

    Deliberately not a bare RuntimeError: api_handler's pre-existing catch-all
    already turns any exception into a 500, so a generic one would let the
    502-mapping tests pass with the HttpError clause reverted.
    """
    import json as json_lib

    import httplib2
    from googleapiclient.errors import HttpError

    error = gmail_403(reason)["error"] if reason else {}
    error["message"] = message
    return HttpError(
        httplib2.Response({"status": status}),
        json_lib.dumps({"error": error}).encode(),
    )


RATE_LIMITED_TEXT = "Rate limit quota exceeded. Wait a minute and try again."


def test_rate_limit_page_says_so(fake_manager, client):
    # Fails if a quota 403 that outlasted the retries renders the generic
    # "Something went wrong." page instead of telling the owner to wait.
    fake_manager.raises = gmail_http_error(403, "Quota exceeded", "rateLimitExceeded")
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 429
    assert RATE_LIMITED_TEXT in response.get_data(as_text=True)


def test_rate_limit_api_says_so(fake_manager, client):
    # Fails if the JSON error for a quota 403 is the generic Gmail message;
    # the page's alert() shows this text to the owner.
    fake_manager.raises = gmail_http_error(403, "Quota exceeded", "rateLimitExceeded")
    response = client.post("/api/mark-read/m1")
    assert response.status_code == 429
    assert response.get_json()["error"] == RATE_LIMITED_TEXT


def test_gmail_outage_page_says_gmail_is_not_responding(fake_manager, client):
    # Fails if a Gmail 5xx renders the generic page.
    fake_manager.raises = gmail_http_error(503)
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 502
    assert "Gmail is not responding" in response.get_data(as_text=True)


def test_network_failure_page_says_gmail_unreachable(fake_manager, client):
    # Fails if a dropped connection renders the generic page.
    fake_manager.raises = ConnectionResetError("reset by peer")
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 502
    assert "Could not reach Gmail" in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "error",
    [
        httplib2.ServerNotFoundError("Unable to find the server"),
        http.client.IncompleteRead(b""),
        google.auth.exceptions.TransportError("network down"),
        OSError(errno.ENETUNREACH, "Network is unreachable"),
    ],
    ids=["dns", "dropped-response", "token-refresh", "no-route"],
)
def test_transport_failures_say_gmail_unreachable(fake_manager, client, error):
    # Fails if an exception the Gmail transport really raises for a lost
    # network (httplib2 wraps DNS failures; google-auth wraps refresh
    # failures) falls through to the generic 500 page.
    fake_manager.raises = error
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 502
    assert "Could not reach Gmail" in response.get_data(as_text=True)


def test_network_failure_api_says_gmail_unreachable(fake_manager, client):
    # Fails if api_handler stops translating a dropped connection, so the
    # JSON error is the generic unexpected-error message with a 500.
    fake_manager.raises = ConnectionResetError("reset by peer")
    response = client.post("/api/mark-read/m1")
    assert response.status_code == 502
    assert response.get_json()["error"] == (
        "Could not reach Gmail. Check your connection and try again."
    )


def test_api_failure_during_gmail_init_is_described(app_module, client, monkeypatch):
    # Fails if init_gmail() sits outside api_handler's translation, so a
    # cold start that cannot reach Gmail answers the generic 500.
    def unreachable():
        raise ConnectionResetError("reset by peer")

    monkeypatch.setattr(app_module, "init_gmail", unreachable)
    response = client.post("/api/mark-read/m1")
    assert response.status_code == 502
    assert "Could not reach Gmail" in response.get_json()["error"]


def test_other_gmail_refusal_names_the_status_only(fake_manager, client):
    # Fails if the API error hides the status, or if Gmail's own error text
    # leaks.
    fake_manager.raises = gmail_http_error(
        403, "secret-internal-detail", "insufficientPermissions"
    )
    response = client.post("/api/mark-read/m1")
    assert response.status_code == 502
    assert response.get_json()["error"] == "Gmail refused the request (HTTP 403)."
    assert "secret-internal-detail" not in response.get_data(as_text=True)


def test_unknown_page_error_stays_generic(fake_manager, client):
    # Fails if an unclassified exception's text reaches the browser.
    fake_manager.raises = RuntimeError("/srv/internal/path")
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 500
    body = response.get_data(as_text=True)
    assert "Something went wrong." in body
    assert "/srv/internal/path" not in body


SINGLE_MESSAGE_ENDPOINTS = [
    "/api/mark-read/m1",
    "/api/mark-unread/m1",
    "/api/add-read-later/m1",
    "/api/remove-read-later/m1",
    "/api/delete/m1",
]


@pytest.mark.parametrize("endpoint", SINGLE_MESSAGE_ENDPOINTS)
def test_ki_01_single_message_routes_report_gmail_failure(
    fake_manager, client, endpoint
):
    # KI-01. Fails if the route answers 200 {"success": true} for a write
    # Gmail rejected, and fails if it answers the pre-existing generic 500
    # instead of 502 (which is what makes this discriminate the new
    # HttpError clause in api_handler).
    fake_manager.raises = gmail_http_error()
    response = client.post(endpoint)
    assert response.status_code == 502
    body = response.get_json()
    assert body["success"] is False
    # Generic message only: Gmail's own error text never reaches the client.
    assert "backend error" not in body["error"]


def test_ki_01_missing_label_is_reported_as_404(fake_manager, client):
    # A label that cannot be resolved is a 404, not a 502 or a silent success.
    from exceptions import ErrorMessages, NotFoundError

    fake_manager.raises = NotFoundError(ErrorMessages.LABEL_NOT_FOUND)
    response = client.post("/api/add-read-later/m1")
    assert response.status_code == 404
    assert response.get_json()["success"] is False


def test_ki_04_status_route_reports_failure(fake_manager, client):
    # KI-04. Fails if a failed lookup answers 200 with fabricated fields,
    # which the page reads as "already read, not in Read Later".
    fake_manager.raises = gmail_http_error()
    response = client.get("/api/message/m1/status")
    assert response.status_code == 502
    assert response.get_json()["success"] is False


def test_ki_02_hierarchy_renders_error_when_listing_fails(fake_manager, client):
    # KI-02. Fails if a listing failure renders the folder page — which looks
    # exactly like a genuinely empty label — instead of an error page.
    fake_manager.raises = gmail_http_error()
    response = client.get("/hierarchy/Media%20Archive")
    assert response.status_code == 502
    assert "No folders or emails at this level" not in response.get_data(as_text=True)


def test_message_page_wires_up_the_status_module(fake_manager, client):
    # The status logic lives in static/js/message-status.js and is unit-tested
    # there. Nothing else checks that the PAGE still loads it and hands it the
    # message id, so dropping either would leave both suites green while the
    # buttons stayed on "Loading..." forever.
    html = client.get("/message/19f1e5a424b98c43").get_data(as_text=True)
    assert "js/message-status.js" in html
    assert "initMessageStatus(" in html
