"""Characterization tests for pure helpers: parse_sender, parse_email_date, CacheStore."""

from email.utils import parsedate_to_datetime

from gmail_manager import CacheStore, parse_email_date, parse_sender


class TestParseSender:
    def test_name_and_email(self):
        assert parse_sender("John Doe <john@example.com>") == (
            "John Doe",
            "john@example.com",
        )

    def test_quoted_name(self):
        assert parse_sender('"Doe, John" <john@example.com>') == (
            "Doe, John",
            "john@example.com",
        )

    def test_bare_email(self):
        assert parse_sender("john@example.com") == ("", "john@example.com")

    def test_name_only_fallback(self):
        assert parse_sender("Just A Name") == ("Just A Name", "")

    def test_empty(self):
        assert parse_sender("") == ("", "")
        assert parse_sender(None) == ("", "")


class TestParseEmailDate:
    def test_valid_rfc2822_date(self):
        date_str = "Mon, 30 Dec 2024 10:15:00 -0800"
        expected = int(parsedate_to_datetime(date_str).timestamp())
        assert parse_email_date(date_str) == expected

    def test_invalid_date_returns_zero(self):
        assert parse_email_date("not a date") == 0

    def test_empty_returns_zero(self):
        assert parse_email_date("") == 0
        assert parse_email_date(None) == 0


class TestCacheStore:
    def test_set_and_get(self):
        cache = CacheStore(ttl=300)
        cache.set("k", {"v": 1})
        assert cache.get("k") == {"v": 1}

    def test_missing_key_returns_none(self):
        cache = CacheStore(ttl=300)
        assert cache.get("missing") is None

    def test_zero_ttl_expires_immediately(self):
        cache = CacheStore(ttl=0)
        cache.set("k", "v")
        assert cache.get("k") is None

    def test_remove(self):
        cache = CacheStore(ttl=300)
        cache.set("k", "v")
        cache.remove("k")
        assert cache.get("k") is None

    def test_clear(self):
        cache = CacheStore(ttl=300)
        cache.set("a", 1)
        cache.set("b", 2)
        cache.clear()
        assert cache.get("a") is None
        assert cache.get("b") is None

    def test_contains(self):
        cache = CacheStore(ttl=300)
        cache.set("k", "v")
        assert cache.contains("k")
        assert not cache.contains("missing")
