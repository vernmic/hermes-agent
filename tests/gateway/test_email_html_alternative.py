"""HTML alternative on email replies. Off unless platforms.email.html_alternative is set."""

from gateway.config import PlatformConfig
from plugins.platforms.email.adapter import EmailAdapter
from plugins.platforms.email.html_alternative import _compose_body


def test_html_alternative_preserves_plain_body_and_escapes_markup():
    body = 'ALERT: <script>bad</script>\n\nRECOMMENDATION: review & verify\n\n```\n<a href="x">\n```'
    alternative = _compose_body(body, True)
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


def test_new_reply_stays_plain_text_when_html_alternative_is_disabled():
    cfg = PlatformConfig.from_dict({"enabled": True, "html_alternative": False})
    adapter = EmailAdapter(cfg)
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

def _standalone_message(monkeypatch, extra, body="hello"):
    """Run the one-shot sender against a fake SMTP server and return the message it sent."""
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from plugins.platforms.email import adapter as adapter_mod

    sent = []
    server = MagicMock()
    server.send_message.side_effect = lambda msg: sent.append(msg)
    monkeypatch.setattr(adapter_mod, "_open_smtp", lambda *a, **k: server)
    monkeypatch.setenv("EMAIL_PASSWORD", "secret")
    pconfig = SimpleNamespace(token=None, api_key=None, extra={
        "address": "hermes@test.com", "password": "secret", "smtp_host": "smtp.test.com", **extra,
    })
    result = asyncio.run(adapter_mod._standalone_send(pconfig, "user@test.com", body))
    assert result["success"] is True
    return sent[0]


def test_standalone_send_stays_plain_text_when_html_alternative_is_disabled(monkeypatch):
    msg = _standalone_message(monkeypatch, {"html_alternative": False})
    assert msg.get_content_type() == "text/plain"
    assert msg.get_payload(decode=True).decode("utf-8") == "hello"


def test_html_alternative_is_on_by_default(monkeypatch):
    adapter = EmailAdapter(PlatformConfig(enabled=True))
    assert adapter._html_alternative is True
    msg, _msg_id, _subject = adapter._new_reply("a@b.c", "hello")
    assert msg.get_payload()[0].get_content_subtype() == "alternative"
    standalone = _standalone_message(monkeypatch, {})
    assert standalone.get_content_type() == "multipart/alternative"


def test_standalone_send_attaches_html_alternative_when_configured(monkeypatch):
    msg = _standalone_message(monkeypatch, {"html_alternative": True})
    assert msg.get_content_type() == "multipart/alternative"
    plain, html = msg.get_payload()
    assert plain.get_content_type() == "text/plain"
    assert plain.get_payload(decode=True).decode("utf-8") == "hello"
    assert html.get_content_type() == "text/html"
    assert "hello" in html.get_payload(decode=True).decode("utf-8")


def test_reply_with_attachment_keeps_plain_first_when_html_alternative_is_enabled(tmp_path):
    cfg = PlatformConfig.from_dict({"enabled": True, "html_alternative": True})
    adapter = EmailAdapter(cfg)
    captured = []
    adapter._smtp_send = lambda msg: captured.append(msg)
    path = tmp_path / "note.txt"
    path.write_text("attachment", encoding="utf-8")

    adapter._send_with_files("a@b.c", "hello", [(path, "note.txt")], lenient=False)

    parts = captured[0].get_payload()
    assert len(parts) == 2
    alternative, attachment = parts
    assert alternative.get_content_subtype() == "alternative"
    assert attachment.get_filename() == "note.txt"
    plain, html = alternative.get_payload()
    assert plain.get_content_type() == "text/plain"
    assert plain.get_payload(decode=True).decode("utf-8") == "hello"
    assert html.get_content_type() == "text/html"
