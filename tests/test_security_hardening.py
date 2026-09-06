"""
Security-hardening tests: session lifecycle, response headers, generic
error messages, and the page-route error decorator.
"""


class TestSessionLifecycle:
    OWNER = "owner@example.com"

    def test_logout_clears_session_and_redirects(self, app_module, client):
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
        response = client.post("/logout")
        assert response.status_code == 302
        with client.session_transaction() as session:
            assert "authenticated_user" not in session

    def test_logout_is_exempt_from_gate(self, app_module, client, monkeypatch):
        # Logout must work even with the gate on and no valid session
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", self.OWNER)
        response = client.post("/logout")
        assert response.status_code in (302, 200)

    def test_permanent_session_lifetime_configured(self, app_module):
        from datetime import timedelta

        lifetime = app_module.app.config["PERMANENT_SESSION_LIFETIME"]
        assert isinstance(lifetime, timedelta)
        assert lifetime.total_seconds() > 0

    def test_login_clears_preexisting_session_data(
        self, app_module, client, monkeypatch
    ):
        """Successful sign-in starts a clean session (drops any attacker-
        seeded keys) before recording the authenticated user."""
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            lambda *a, **kw: "owner@example.com",
        )
        with client.session_transaction() as session:
            session["oauth_state"] = "s1"
            session["attacker_planted"] = "evil"
        client.get("/oauth2callback?code=x&state=s1")
        with client.session_transaction() as session:
            assert "attacker_planted" not in session
            assert session.get("authenticated_user") == "owner@example.com"

    def test_login_reissues_session_cookie(self, app_module, client, monkeypatch):
        """Rotation belt-and-suspenders: a successful sign-in emits a fresh
        Set-Cookie, so the browser holds a newly-signed session cookie rather
        than continuing the pre-login one."""
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            lambda *a, **kw: "owner@example.com",
        )
        with client.session_transaction() as session:
            session["oauth_state"] = "s1"
        response = client.get("/oauth2callback?code=x&state=s1")
        assert "session=" in response.headers.get("Set-Cookie", "")


class TestSignOutEverywhere:
    """A persisted session epoch is stamped into each session at login and
    checked by the gate; 'Sign out everywhere' bumps it, invalidating every
    existing session."""

    OWNER = "owner@example.com"

    def test_login_stamps_current_epoch(self, app_module, client, monkeypatch):
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            lambda *a, **kw: self.OWNER,
        )
        monkeypatch.setattr(app_module, "get_session_epoch", lambda: 7)
        with client.session_transaction() as session:
            session["oauth_state"] = "s1"
        client.get("/oauth2callback?code=x&state=s1")
        with client.session_transaction() as session:
            assert session.get("session_epoch") == 7

    def test_stale_epoch_session_is_rejected(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", self.OWNER)
        monkeypatch.setattr(app_module, "get_session_epoch", lambda: 5)
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
            session["session_epoch"] = 4  # stale: signed out everywhere since
        response = client.get("/")
        assert response.status_code == 302
        assert "/authorize" in response.headers["Location"]

    def test_matching_epoch_session_passes(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", self.OWNER)
        monkeypatch.setattr(app_module, "get_session_epoch", lambda: 5)
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
            session["session_epoch"] = 5
        assert client.get("/").status_code == 200

    def test_logout_all_bumps_epoch_and_clears_session(
        self, app_module, client, monkeypatch
    ):
        bumped = []
        monkeypatch.setattr(
            app_module, "bump_session_epoch", lambda: (bumped.append(True), 1)[1]
        )
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
        response = client.post("/logout-all")
        assert response.status_code == 302
        assert bumped == [True]
        with client.session_transaction() as session:
            assert "authenticated_user" not in session


class TestLoginNotification:
    """A successful sign-in emits one greppable structured log line so a
    Cloud Monitoring log-based alert can email the owner on every login."""

    MARKER = "login-event"

    def _arrange_success(self, app_module, client, monkeypatch):
        monkeypatch.setattr(
            app_module.authenticator,
            "handle_oauth_callback",
            lambda *a, **kw: "owner@example.com",
        )
        with client.session_transaction() as session:
            session["oauth_state"] = "s1"

    def _login_lines(self, caplog):
        return [r.getMessage() for r in caplog.records if self.MARKER in r.getMessage()]

    def test_successful_login_logs_structured_event(
        self, app_module, client, monkeypatch, caplog
    ):
        import logging

        self._arrange_success(app_module, client, monkeypatch)
        with caplog.at_level(logging.INFO):
            client.get(
                "/oauth2callback?code=x&state=s1",
                headers={"User-Agent": "PhoneBrowser/1.0"},
            )
        lines = self._login_lines(caplog)
        assert len(lines) == 1
        assert "owner@example.com" in lines[0]
        assert "PhoneBrowser/1.0" in lines[0]
        assert "ip=" in lines[0]

    def test_rejected_login_logs_no_event(
        self, app_module, client, monkeypatch, caplog
    ):
        import logging

        from exceptions import AuthenticationError

        def reject(*a, **kw):
            raise AuthenticationError("wrong account")

        monkeypatch.setattr(app_module.authenticator, "handle_oauth_callback", reject)
        with client.session_transaction() as session:
            session["oauth_state"] = "s1"
        with caplog.at_level(logging.INFO):
            client.get("/oauth2callback?code=x&state=s1")
        assert self._login_lines(caplog) == []


class TestSecurityHeaders:
    def test_security_headers_present(self, app_module, fake_manager, client):
        response = client.get("/")
        assert response.headers.get("X-Frame-Options") == "DENY"
        assert response.headers.get("X-Content-Type-Options") == "nosniff"
        assert "Referrer-Policy" in response.headers
        assert "Content-Security-Policy" in response.headers

    def test_csp_forbids_framing(self, app_module, fake_manager, client):
        csp = client.get("/").headers.get("Content-Security-Policy", "")
        assert "frame-ancestors 'none'" in csp

    def test_html_responses_are_never_cached(self, app_module, fake_manager, client):
        """HTML pages carry no-store, so a back-navigation refetches counts
        and read state rather than showing a stale page.

        Fails if `add_header` stops setting the cache headers on HTML. This is
        the only guard on that behavior: base.html used to repeat it as
        <meta http-equiv="Cache-Control">, which browsers ignore, so the
        response header is what has always done the work.
        """
        response = client.get("/")
        assert "no-store" in response.headers.get("Cache-Control", "")

    def test_static_files_are_still_cacheable(self, app_module, fake_manager, client):
        """The no-store rule is scoped to HTML by content type.

        Fails if `add_header` widens to every response, which would make the
        browser refetch the CSS and JS on each page view.
        """
        response = client.get("/static/css/style.css")
        assert response.status_code == 200
        assert "no-store" not in response.headers.get("Cache-Control", "")


class TestCspNonce:
    @staticmethod
    def _nonce_from_header(csp):
        import re

        match = re.search(r"'nonce-([^']+)'", csp)
        return match.group(1) if match else None

    @staticmethod
    def _directive(csp, name):
        for part in csp.split(";"):
            part = part.strip()
            if part.startswith(name + " ") or part == name:
                return part
        return ""

    def test_script_src_uses_nonce_not_unsafe_inline(
        self, app_module, fake_manager, client
    ):
        csp = client.get("/").headers.get("Content-Security-Policy", "")
        script_src = self._directive(csp, "script-src")
        assert "'nonce-" in script_src
        assert "'unsafe-inline'" not in script_src

    def test_inline_scripts_carry_the_header_nonce(
        self, app_module, fake_manager, client
    ):
        response = client.get("/")
        nonce = self._nonce_from_header(
            response.headers.get("Content-Security-Policy", "")
        )
        assert nonce
        # The inline <script> block from base.html must carry that exact nonce
        assert f'<script nonce="{nonce}">' in response.get_data(as_text=True)

    def test_nonce_differs_per_request(self, app_module, fake_manager, client):
        first = self._nonce_from_header(
            client.get("/").headers.get("Content-Security-Policy", "")
        )
        second = self._nonce_from_header(
            client.get("/").headers.get("Content-Security-Policy", "")
        )
        assert first and second and first != second

    def test_style_src_still_allows_inline(self, app_module, fake_manager, client):
        # Sanitized email bodies rely on inline styles; keep unsafe-inline there
        csp = client.get("/").headers.get("Content-Security-Policy", "")
        assert "'unsafe-inline'" in self._directive(csp, "style-src")

    def test_csp_declares_frame_src_self(self, app_module, fake_manager, client):
        # Pins the policy shape only. It deliberately does NOT claim to prove
        # the email iframe is permitted: a srcdoc document inherits this
        # document's policy rather than being matched against frame-src, so
        # this directive is declared for explicitness and gates nothing.
        # Whether the frame actually renders is a manual check (UNK-06).
        csp = client.get("/").headers.get("Content-Security-Policy", "")
        assert "'self'" in self._directive(csp, "frame-src")

    def test_frame_ancestors_still_blocks_others_framing_us(
        self, app_module, fake_manager, client
    ):
        # frame-src and frame-ancestors are different directives; adding the
        # former must not be mistaken for relaxing the latter.
        csp = client.get("/").headers.get("Content-Security-Policy", "")
        assert "'none'" in self._directive(csp, "frame-ancestors")


class TestNoInlineEventHandlers:
    """Inline on*= handlers are blocked once unsafe-inline is dropped from
    script-src, so no rendered page may rely on them."""

    def test_base_layout_has_no_inline_handlers(self, app_module, fake_manager, client):
        assert "onclick=" not in client.get("/").get_data(as_text=True)

    def test_message_page_has_no_inline_handlers(
        self, app_module, fake_manager, client
    ):
        # Use a hex id: the /message route rejects non-hex ids (junk from
        # relative image URLs) with a 404 before rendering the page.
        fake_manager.message_details = {
            "aa11bb22": {
                "id": "aa11bb22",
                "subject": "Hi",
                "sender": "a@b.com",
                "date": "today",
                "body": "<p>hello</p>",
            }
        }
        assert "onclick=" not in client.get("/message/aa11bb22").get_data(as_text=True)


class TestGenericErrorMessages:
    def test_api_handler_hides_internal_exception_text(
        self, app_module, fake_manager, client, monkeypatch
    ):
        def boom(message_id):
            raise RuntimeError("internal-secret-path-/etc/passwd")

        monkeypatch.setattr(app_module.gmail_manager, "mark_as_read", boom)
        response = client.post("/api/mark-read/m1")
        assert response.status_code == 500
        body = response.get_data(as_text=True)
        assert "internal-secret-path" not in body
        assert response.get_json()["success"] is False

    def test_page_route_hides_internal_exception_text(
        self, app_module, fake_manager, client, monkeypatch
    ):
        def boom(label_path):
            raise RuntimeError("internal-secret-path-/etc/passwd")

        monkeypatch.setattr(app_module.gmail_manager, "get_immediate_children", boom)
        response = client.get("/hierarchy/Media%20Archive")
        assert response.status_code == 500
        assert "internal-secret-path" not in response.get_data(as_text=True)

    def test_page_route_still_redirects_on_auth_required(
        self, app_module, client, monkeypatch
    ):
        monkeypatch.setattr(app_module, "service", None)
        monkeypatch.setattr(app_module, "gmail_manager", None)
        monkeypatch.setattr(
            app_module.authenticator, "needs_authorization", lambda: True
        )
        response = client.get("/hierarchy/Media%20Archive")
        assert response.status_code == 302
        assert "/authorize" in response.headers["Location"]


class TestProxyFix:
    def test_x_forwarded_host_not_trusted(self, app_module):
        # x_host trust dropped: Cloud Run doesn't strip client X-Forwarded-Host
        assert app_module.app.wsgi_app.x_host == 0
        # but proto is still honored for https detection behind the proxy
        assert app_module.app.wsgi_app.x_proto == 1


class TestLogoutUi:
    OWNER = "owner@example.com"

    def test_signout_control_shown_when_gate_enabled(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", self.OWNER)
        monkeypatch.setattr(app_module, "get_session_epoch", lambda: 0)
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
            session["session_epoch"] = 0
        body = client.get("/").get_data(as_text=True)
        assert 'action="/logout"' in body
        assert 'action="/logout-all"' in body
        assert 'method="POST"' in body or 'method="post"' in body

    def test_signout_control_hidden_without_gate(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", None)
        body = client.get("/").get_data(as_text=True)
        assert 'action="/logout"' not in body


class TestMessagePageErrorHandling:
    def test_failed_fetch_shows_error_page_not_empty_shell(
        self, app_module, fake_manager, client, monkeypatch
    ):
        """When get_message_details raises (persistent fetch failure), the
        message route must return an error page — not a 200 shell with an
        empty MESSAGE_ID that then fires /api/message//status."""

        def boom(message_id, use_cache=True):
            raise RuntimeError("transient fetch failure")

        monkeypatch.setattr(app_module.gmail_manager, "get_message_details", boom)
        # Hex id passes the route guard so the (failing) fetch is reached.
        response = client.get("/message/aa11bb22")
        assert response.status_code == 500
        assert "const MESSAGE_ID = '';" not in response.get_data(as_text=True)
