"""Characterization tests for sanitize_html — locks in current behavior."""

from gmail_manager import sanitize_html


def test_empty_input_returns_empty_string():
    assert sanitize_html("") == ""
    assert sanitize_html(None) == ""


def test_script_tag_and_contents_removed():
    html = "<p>hi</p><script>alert('xss')</script><p>bye</p>"
    result = sanitize_html(html)
    assert "script" not in result
    assert "alert" not in result
    assert "<p>hi</p>" in result
    assert "<p>bye</p>" in result


def test_style_tag_and_contents_removed():
    html = "<style>body { color: red; }</style><p>text</p>"
    result = sanitize_html(html)
    assert "style" not in result
    assert "color" not in result
    assert "<p>text</p>" in result


def test_allowed_tags_and_attributes_preserved():
    html = '<a href="https://example.com" target="_blank">link</a>'
    result = sanitize_html(html)
    assert 'href="https://example.com"' in result
    assert 'target="_blank"' in result


def test_disallowed_tag_stripped_but_text_kept():
    html = "<form><input><p>keep me</p></form>"
    result = sanitize_html(html)
    assert "<form>" not in result
    assert "<input" not in result
    assert "keep me" in result


def test_event_handler_attributes_removed():
    html = '<div onclick="steal()">content</div>'
    result = sanitize_html(html)
    assert "onclick" not in result
    assert "content" in result


def test_img_keeps_src_and_dimensions():
    html = (
        '<img src="https://example.com/pic.png" width="100" height="50" onerror="x()">'
    )
    result = sanitize_html(html)
    assert 'src="https://example.com/pic.png"' in result
    assert 'width="100"' in result
    assert "onerror" not in result
