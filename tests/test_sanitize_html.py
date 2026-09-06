"""Characterization tests for sanitize_html — locks in current behavior."""

import re

from gmail_manager import sanitize_html


def anchor_attrs(html):
    """Attributes of the first <a> in a sanitized fragment."""
    match = re.search(r"<a\b([^>]*)>", html)
    assert match, f"no <a> in {html!r}"
    return dict(re.findall(r'([\w-]+)="([^"]*)"', match.group(1)))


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


def test_style_block_preserved():
    # <style> blocks now survive: the email renders in a sandboxed iframe, so
    # their CSS is scope-isolated. (Previously stripped wholesale for XSS safety.)
    html = "<style>.hdr { color: red; }</style><p>text</p>"
    result = sanitize_html(html)
    assert "<style>" in result
    assert "color: red" in result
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


def test_safe_inline_style_preserved():
    # With a CSS sanitizer configured, safe inline styles survive (they were
    # previously dropped wholesale, degrading newsletter rendering).
    result = sanitize_html('<p style="color: red;">hi</p>')
    assert "color" in result
    assert "red" in result


def test_inline_style_passed_through_unfiltered():
    # Inline styles now pass through verbatim (the iframe contains them), so even
    # a previously-dropped property like `position` survives.
    result = sanitize_html('<p style="color: red; position: fixed;">hi</p>')
    assert "color: red" in result
    assert "position: fixed" in result


def test_style_block_child_combinator_preserved():
    # bleach's serializer escapes `>` to `&gt;` inside <style>, breaking
    # child-combinator selectors; extract-and-reinsert keeps the CSS verbatim.
    result = sanitize_html("<style>a > span { color: red; }</style>")
    assert "a > span" in result
    assert "&gt;" not in result


def test_style_block_content_string_preserved():
    result = sanitize_html('<style>.x::before { content: "<>"; }</style>')
    assert 'content: "<>"' in result


def test_style_breakout_script_is_stripped():
    # A </style><script> breakout must not smuggle JS through the style path.
    result = sanitize_html("<style>a{color:red}</style><script>alert(1)</script>")
    assert "a{color:red}" in result
    assert "alert" not in result
    assert "<script" not in result


def test_script_nested_inside_style_is_stripped():
    # A <script> nested inside <style> must still be removed: the pre-strip
    # runs before bleach, so no script text reaches the <style> rawtext output.
    result = sanitize_html("<style><script>alert(document.cookie)</script></style>")
    assert "alert" not in result
    assert "<script" not in result


def test_disallowed_attribute_on_style_tag_is_stripped():
    result = sanitize_html('<style onmouseover="alert(2)">a{color:red}</style>')
    assert "onmouseover" not in result
    assert "a{color:red}" in result


def test_escaped_markup_inside_style_is_not_decoded():
    # Entities already present in the source must STAY escaped. Decoding them
    # would materialize real, non-allow-listed markup — a sanitizer bypass.
    result = sanitize_html(
        "<style>&lt;/style&gt;&lt;img src=x onerror=alert(1)&gt;</style>"
    )
    assert "<img" not in result
    assert "&lt;img" in result


def test_style_entity_not_corrupted():
    # The old un-escape approach mangled this into content:""" (a CSS parse error).
    result = sanitize_html('<style>a{content:"&quot;"}</style>')
    assert 'content:"&quot;"' in result


def test_sanitize_html_is_thread_safe():
    """Concurrent sanitization must not corrupt or cross-contaminate output.

    Production runs one gunicorn worker with eight threads, so sanitize_html is
    called concurrently for different messages. A shared bleach Cleaner holds a
    stateful html5lib parser: under load it raises
    "Tried to process start tag p in RCDATA/RAWTEXT mode" and, worse, returns
    one thread's message body to another.
    """
    import re as _re
    import threading

    failures = []

    def work(n):
        # Distinctive per thread, with a <style> block so the rawtext parser
        # path — where the shared-parser corruption shows up — is exercised.
        doc = f"<style>.c{n}{{color:red}}</style><p class='c{n}'>body{n}</p>" * 12
        try:
            for _ in range(60):
                out = sanitize_html(doc)
                if f"body{n}" not in out:
                    failures.append(f"thread {n}: own content missing")
                    return
                # Any other thread's marker in this thread's output is a leak.
                if _re.search(r"body(?!%d\b)\d+" % n, out):
                    failures.append(f"thread {n}: saw another thread's body")
                    return
        except Exception as exc:  # parser state corruption surfaces here
            failures.append(f"thread {n}: {type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not failures, failures


def test_links_are_forced_into_a_new_disowned_tab():
    # The sandbox carries allow-popups-to-escape-sandbox, so a link opens an
    # un-sandboxed tab. Without noopener that tab can reach back through
    # window.opener and navigate the app's own tab away.
    result = sanitize_html('<a href="https://example.test/">read</a>')
    assert 'target="_blank"' in result
    assert 'rel="noopener noreferrer"' in result


def test_link_target_and_rel_from_the_email_are_overridden():
    # An element's own target beats a <base> default, so the email's values
    # must be replaced, not merely defaulted.
    result = sanitize_html(
        '<a href="https://example.test/" target="_self" rel="opener">x</a>'
    )
    assert 'target="_blank"' in result
    assert 'rel="noopener noreferrer"' in result
    assert "_self" not in result
    assert 'rel="opener"' not in result


def test_relative_image_src_is_dropped():
    # A srcdoc document resolves relative URLs against the parent and, being
    # same-origin, sends the session cookie. <img src="/authorize"> would fire
    # an authenticated GET at the app just by opening the message.
    result = sanitize_html('<img src="/authorize" alt="x">')
    assert "/authorize" not in result


def test_protocol_relative_image_src_is_dropped():
    result = sanitize_html('<img src="//evil.test/pixel.gif">')
    assert "evil.test" not in result


def test_absolute_image_src_survives():
    # Remote images still load; blocking them is ENH-04, not this change.
    result = sanitize_html('<img src="https://cdn.test/logo.png" alt="logo">')
    assert 'src="https://cdn.test/logo.png"' in result
    assert 'alt="logo"' in result


def test_image_src_scheme_check_is_case_insensitive():
    # URL schemes are case-insensitive (RFC 3986) and mixed case appears in
    # real mail. Dropping these would lose images for no security gain.
    result = sanitize_html('<img src="HTTPS://cdn.test/logo.png">')
    assert "cdn.test/logo.png" in result


def test_image_src_tolerates_surrounding_whitespace():
    # Browsers strip whitespace around URL attributes before fetching.
    result = sanitize_html('<img src="  https://cdn.test/logo.png  ">')
    assert "cdn.test/logo.png" in result


def test_fragment_links_are_left_in_place():
    # A newsletter table-of-contents uses in-document anchors. Forcing
    # target="_blank" on those opens a new tab of this very page instead of
    # scrolling, so the rewrite must skip fragment-only hrefs.
    attrs = anchor_attrs(sanitize_html('<a href="#section2">jump</a>'))
    # Assert absence, not just "not _blank": target="_top" would pass the
    # weaker check while navigating the app's own top-level document.
    assert attrs["href"] == "#section2"
    assert "target" not in attrs
    assert "rel" not in attrs


def test_images_keep_the_globally_allowed_styling_attributes():
    # bleach does not fall back to the "*" list once an element-specific
    # callable is supplied, so the img predicate has to allow those itself.
    # Newsletters size and place images with class and inline style, which is
    # the fidelity this whole feature exists to preserve.
    result = sanitize_html(
        '<img src="https://c.test/a.png" class="hero" id="top" '
        'style="display:block" title="t" alt="a" width="10">'
    )
    for expected in ('class="hero"', 'id="top"', "display:block", 'title="t"'):
        assert expected in result, expected


def test_style_element_keeps_its_media_attribute():
    # Dropping media turns print-only or width-conditional CSS into
    # unconditional screen CSS, which misrenders the message.
    result = sanitize_html('<style media="print">a{color:red}</style>')
    assert 'media="print"' in result


def test_fragment_links_do_not_keep_email_supplied_target():
    # The fragment branch skips the rewrite so a table of contents still
    # scrolls; it must still strip navigation attributes the email set, or
    # `<a href="#x" target="_blank">` opens a second copy of the page.
    attrs = anchor_attrs(
        sanitize_html('<a href="#x" target="_blank" rel="opener">t</a>')
    )
    assert attrs["href"] == "#x"
    assert "target" not in attrs
    assert "rel" not in attrs


def test_entity_encoded_fragment_is_treated_as_a_fragment():
    # &#x23; is '#'. Classifying on the raw attribute text misreads this as an
    # external link and rewrites it to open a new tab.
    attrs = anchor_attrs(sanitize_html('<a href="&#x23;x">t</a>'))
    assert "target" not in attrs
    assert "rel" not in attrs


def test_named_entity_href_is_not_treated_as_a_fragment():
    # `&num;` is a named entity for '#', but bleach re-escapes the ampersand,
    # so the browser sees the literal relative URL `&num;x` — not a fragment.
    # Classifying on a full html.unescape() would strip target/rel from a link
    # that really does navigate.
    result = sanitize_html('<a href="&num;x" target="_self">t</a>')
    assert 'target="_blank"' in result
    assert 'rel="noopener noreferrer"' in result


def test_numeric_entity_fragments_are_still_treated_as_fragments():
    # Numeric character references survive bleach unchanged, so the browser
    # does decode these to '#x'.
    for href in ("&#x23;x", "&#35;x", "&#X23;x", "  #x  "):
        attrs = anchor_attrs(sanitize_html(f'<a href="{href}" target="_self">t</a>'))
        assert "target" not in attrs, href
        assert "rel" not in attrs, href


def test_overlong_numeric_entity_does_not_break_sanitization():
    # Python raises ValueError past 4300 digits in int(), so an email carrying
    # `&#<5000 digits>;` made itself unrenderable — sanitize_html raised and
    # the reader got an error page instead of the message.
    result = sanitize_html('<a href="&#' + "9" * 5000 + ';x">t</a>')
    assert "<a" in result


def test_unicode_whitespace_is_not_treated_as_url_whitespace():
    # `&#160;` is a non-breaking space. Python's str.strip() removes it, but a
    # browser's URL parser does not, so the href is the relative URL
    # " #x" and the link really does navigate.
    result = sanitize_html('<a href="&#160;#x" target="_self">t</a>')
    assert 'target="_blank"' in result


def test_style_closing_tag_variants_end_the_rawtext():
    # Every existing breakout fixture used the exact spelling `</style>`. A
    # regex-based reimplementation with a case-sensitive exact boundary would
    # pass those while mishandling the variants a browser accepts, letting
    # markup after the block escape as live nodes.
    for closer in ("</style>", "</STYLE>", "</Style>", "</style >", "</style\t>"):
        payload = f"<style>a{{color:red}}{closer}<img src=x onerror=alert(1)>"
        result = sanitize_html(payload)
        assert "onerror" not in result, closer
        assert "alert(1)" not in result, closer


def test_unclosed_style_at_eof_keeps_trailing_markup_inside_the_block():
    # An unclosed <style> swallows the rest of the body as CSS text (UNK-07):
    # a fidelity loss, never a security one. The trailing markup must stay
    # WITHIN the rawtext — as text the browser parses as CSS — and must not
    # escape as a sibling element.
    result = sanitize_html("<style>a{color:red}<img src=x onerror=alert(1)>")
    assert result.count("<style>") == 1
    assert result.endswith("</style>")
    body = result[len("<style>") : -len("</style>")]
    # The payload is inside the block, so it is CSS text and never a node.
    assert "<img src=x onerror=alert(1)>" in body
    assert "<img" not in result[result.index("</style>") :]


def test_img_src_scheme_policy():
    # Positive cases exercised only https before, so rejecting all http:// was
    # a passing mutation. The negative table covers schemes bleach's own
    # protocol list may accept, which would slip past a predicate that only
    # rejected relative URLs.
    allowed = [
        "http://c.test/a.png",
        "https://c.test/a.png",
        "HTTP://c.test/a.png",
        "  https://c.test/a.png  ",
    ]
    rejected = [
        "/authorize",
        "//evil.test/p.gif",
        "ftp://evil.test/p.gif",
        "file:///etc/passwd",
        "data:image/gif;base64,R0lGOD",
        "blob:https://c.test/abc",
        "javascript:alert(1)",
        "httpx://c.test/a.png",
        "jav\tascript:alert(1)",
        "",
    ]
    for src in allowed:
        result = sanitize_html(f'<img src="{src}" alt="a">')
        assert "c.test/a.png" in result, src
    for src in rejected:
        result = sanitize_html(f'<img src="{src}" alt="a">')
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', result))
        assert "src" not in attrs, f"{src!r} survived as {result!r}"


def test_img_src_predicate_in_isolation():
    """The predicate's own scheme policy, independent of bleach.

    The integration test above asserts the observable outcome, but bleach's
    protocol allowlist (http/https/mailto) rejects several of those schemes on
    its own — so widening this predicate to accept, say, ftp: still passes it.
    Testing the predicate directly is what catches a regression in OUR layer,
    which is the stricter of the two: bleach would allow `mailto:` on an img.
    """
    from gmail_manager import _img_attribute_allowed as allowed

    for src in (
        "http://c.test/a.png",
        "https://c.test/a.png",
        "HTTPS://c.test/a.png",
        "  https://c.test/a.png  ",
    ):
        assert allowed("img", "src", src) is True, src

    for src in (
        "/authorize",
        "//evil.test/p.gif",
        "ftp://evil.test/p.gif",
        "mailto:someone@example.test",
        "file:///etc/passwd",
        "data:image/gif;base64,R0lGOD",
        "blob:https://c.test/abc",
        "javascript:alert(1)",
        "httpx://c.test/a.png",
        # Bleach strips this independently, so the integration test passes even
        # if the predicate accepts it. Only a direct call catches that.
        "jav\tascript:alert(1)",
        "jav\nascript:alert(1)",
        " javascript:alert(1)",
        "",
    ):
        assert allowed("img", "src", src) is False, src

    # Non-src attributes fall through to the global list plus img's own.
    for name in ("alt", "width", "height", "class", "style", "id", "title"):
        assert allowed("img", name, "x") is True, name
    assert allowed("img", "onerror", "alert(1)") is False
    assert allowed("img", "srcset", "https://c.test/a.png 2x") is False


def test_zero_padded_overlong_entity_does_not_break_sanitization():
    # lstrip("0") made the significant length small, so the guard let a
    # 5000-character digit run reach bleach's unbounded int(). It only raises
    # in ATTRIBUTE context — a text-content probe misses it entirely.
    padded = "0" * 5000 + "35"
    for markup in (
        f'<a href="&#{padded};x">t</a>',
        f'<p title="&#{padded};">t</p>',
        f"<p>&#{padded};</p>",
        f'<a href="&#x{"0" * 5000}23;y">t</a>',
    ):
        assert sanitize_html(markup)


def test_zero_padded_fragment_matches_browser_classification():
    # bleach preserves `&#000000035;`, so a browser decodes it to '#'. The
    # bounded regex refused to decode it and handed the link a target.
    attrs = anchor_attrs(sanitize_html('<a href="&#000000035;x">t</a>'))
    assert "target" not in attrs
    assert "rel" not in attrs


def test_invalid_code_point_entity_is_not_treated_as_a_fragment():
    # bleach rejects `&#0;` (its check is 0 < code < 0x110000) and serializes
    # it as `&amp;#0;`, so the browser sees the relative URL "&#0;#x" and the
    # link really does navigate. Decoding it to NUL and stripping it made the
    # classifier call it a fragment.
    attrs = anchor_attrs(sanitize_html('<a href="&#0;#x">t</a>'))
    assert attrs.get("target") == "_blank"
    assert attrs.get("rel") == "noopener noreferrer"
