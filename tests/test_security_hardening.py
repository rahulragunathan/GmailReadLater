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
        with client.session_transaction() as session:
            session["authenticated_user"] = self.OWNER
        body = client.get("/").get_data(as_text=True)
        assert 'action="/logout"' in body
        assert 'method="POST"' in body or 'method="post"' in body

    def test_signout_control_hidden_without_gate(
        self, app_module, fake_manager, client, monkeypatch
    ):
        monkeypatch.setattr(app_module.Config, "ALLOWED_USER_EMAIL", None)
        body = client.get("/").get_data(as_text=True)
        assert 'action="/logout"' not in body
