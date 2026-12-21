"""Styled HTML alternative for an outbound email body.

Off unless ``platforms.email.html_alternative`` is set. The plain part stays
first so clients that ignore HTML still see the original text.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import re
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

_EMAIL_HTML_STYLE = """\
body{font-family:-apple-system,'Segoe UI',Roboto,Arial,sans-serif;font-size:15px;line-height:1.55;\
color:#1f2430;background:#ffffff;margin:0;padding:24px;}\
.container{max-width:680px;margin:0 auto;}\
.header{border-bottom:3px solid #4f6df5;padding-bottom:12px;margin-bottom:20px;}\
.header .brand{font-size:13px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:#4f6df5;}\
.header .date{font-size:12px;color:#8a91a3;margin-top:2px;}\
h1{font-size:20px;margin:0 0 16px;}h2{font-size:16px;margin:24px 0 8px;color:#2a3142;}\
p{margin:0 0 12px;}\
.alert{background:#fdecea;border-left:4px solid #d93025;color:#8f1a12;padding:10px 14px;border-radius:4px;margin:0 0 16px;font-weight:600;}\
.rec{background:#f3f6ff;border-left:4px solid #4f6df5;padding:10px 14px;border-radius:4px;margin:0 0 12px;}\
.rec .label{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#4f6df5;}\
.status{color:#545b6e;font-size:14px;}\
pre,code{font-family:ui-monospace,Consolas,monospace;font-size:13px;background:#f4f5f8;border-radius:4px;}\
pre{padding:10px 12px;overflow-x:auto;}code{padding:1px 4px;}\
.footer{margin-top:28px;padding-top:12px;border-top:1px solid #e6e8ee;font-size:12px;color:#8a91a3;}\
@media(prefers-color-scheme:dark){body{background:#161a23;color:#dfe3ec;}h2{color:#c8cede;}\
pre,code{background:#222836;}.footer{border-top-color:#2a3040;}}\
"""

_HEADING = re.compile(r"^#{1,3}\s+")
_LIST_ITEM = re.compile(r"^([-*]|\d+\.)\s+")


def _esc(text: str) -> str:
    return _html.escape(text, quote=False)


def _plain_to_html(body: str) -> str:
    """Escape a plain body, then restore the structure briefs actually use.

    ALERT lines, EVALUATION/RECOMMENDATION lines, headings, fenced code,
    lists and paragraphs. No external assets.
    """
    out: list[str] = []
    in_code = False
    code_buf: list[str] = []
    para_buf: list[str] = []

    def flush_para() -> None:
        if para_buf:
            out.append("<p>" + "<br>".join(_esc(line) for line in para_buf) + "</p>")
            para_buf.clear()

    for raw in body.splitlines():
        stripped = raw.strip()
        if stripped.startswith("```"):
            flush_para()
            if in_code:
                out.append("<pre><code>" + "\n".join(_esc(line) for line in code_buf) + "</code></pre>")
                code_buf.clear()
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(raw)
            continue
        if not stripped:
            flush_para()
            continue
        upper = stripped.upper()
        if stripped == "ALERT" or upper.startswith("ALERT"):
            flush_para()
            out.append('<div class="alert">' + _esc(stripped) + "</div>")
            continue
        if upper.startswith(("EVALUATION:", "RECOMMENDATION:")):
            flush_para()
            label, _, rest = stripped.partition(":")
            out.append(
                '<div class="rec"><span class="label">' + _esc(label) + "</span><br>"
                + _esc(rest.strip()) + "</div>")
            continue
        if _HEADING.match(stripped):
            flush_para()
            out.append("<h2>" + _esc(stripped.lstrip("# ").strip()) + "</h2>")
            continue
        if _LIST_ITEM.match(stripped):
            flush_para()
            out.append('<p class="status">' + _esc(stripped) + "</p>")
            continue
        para_buf.append(raw)
    flush_para()
    if in_code and code_buf:
        out.append("<pre><code>" + "\n".join(_esc(line) for line in code_buf) + "</code></pre>")
    return "".join(out)


def _compose_body(body: str, html_alternative: bool) -> MIMEText | MIMEMultipart:
    """The body container: plain text when off, plain-first alternative when on.

    MIME order matters: clients that prefer HTML take the last alternative.
    """
    if not html_alternative:
        return MIMEText(body, "plain", "utf-8")
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(body, "plain", "utf-8"))
    date_line = _dt.datetime.now().strftime("%A, %B %d, %Y")
    html = (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        "<style>" + _EMAIL_HTML_STYLE + "</style></head><body><div class='container'>"
        "<div class='header'><div class='brand'>Hermes Agent</div>"
        f"<div class='date'>{date_line}</div></div>"
        + _plain_to_html(body)
        + "<div class='footer'>Sent by Hermes Agent &middot; replies go to the agent</div>"
        "</div></body></html>"
    )
    alt.attach(MIMEText(html, "html", "utf-8"))
    return alt
