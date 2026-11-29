"""HTML alternative on email replies. Off unless platforms.email.html_alternative is set."""

from email.mime.multipart import MIMEMultipart

from gateway.config import PlatformConfig
from plugins.platforms.email.adapter import EmailAdapter, _build_email_body


def test_html_alternative_preserves_plain_body_and_escapes_markup():
    body = 'ALERT: <script>bad</script>\n\nRECOMMENDATION: review & verify\n\n```\n<a href="x">\n```'
    msg = MIMEMultipart("mixed")
    _build_email_body(msg, body)
    alternative = msg.get_payload()[0]
    assert alternative.get_content_subtype() == "alternative"
    plain, html = alternative.get_payload()
    assert plain.get_content_type() == "text/plain"
    assert plain.get_payload(decode=True).decode("utf-8") == body
    rendered = html.get_payload(decode=True).decode("utf-8")
    assert html.get_content_type() == "text/html"
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "review &amp; verify" in rendered
    assert '<pre><code>&lt;a href="x"&gt;</code></pre>' in rendered


def test_new_reply_stays_plain_text_unless_html_alternative_is_enabled():
    adapter = EmailAdapter(PlatformConfig(enabled=True))
    assert adapter._html_alternative is False
    msg, _msg_id, _subject = adapter._new_reply("a@b.c", "hello")
    part = msg.get_payload()[0]
    assert part.get_content_type() == "text/plain"
    assert part.get_payload(decode=True).decode("utf-8") == "hello"
    assert not any(part.get_content_type() == "text/html" for part in msg.walk())


def test_new_reply_attaches_html_alternative_when_configured():
    cfg = PlatformConfig.from_dict({"enabled": True, "html_alternative": True})
    adapter = EmailAdapter(cfg)
    assert adapter._html_alternative is True
    msg, _msg_id, _subject = adapter._new_reply("a@b.c", "hello")
    alternative = msg.get_payload()[0]
    assert alternative.get_content_subtype() == "alternative"
    plain, html = alternative.get_payload()
    assert plain.get_content_type() == "text/plain"
    assert plain.get_payload(decode=True).decode("utf-8") == "hello"
    assert html.get_content_type() == "text/html"
    assert "hello" in html.get_payload(decode=True).decode("utf-8")
