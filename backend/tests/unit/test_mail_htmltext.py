"""Email HTML must reach the UI as clean text, never as markup (the page used to show HTML code for some mails)."""
import base64

from app.mail.htmltext import clean_text, html_to_text, looks_like_html
from app.mail.providers.gmail import extract_body


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode()


def _part(mime: str, text: str) -> dict:
    return {"mimeType": mime, "body": {"data": _b64(text)}}


def test_markup_never_survives_and_structure_does():
    out = html_to_text("<html><head><title>T</title><style>p{color:red}</style></head><body><h1>Hello</h1><p>First&nbsp;para</p>"
                       "<p>Second <b>bold</b> para</p><ul><li>One</li><li>Two</li></ul><script>alert(1)</script></body></html>")
    assert "<" not in out and "alert" not in out and "color:red" not in out and out.count("T\n") == 0
    assert out.splitlines()[0] == "Hello"
    assert "First para\n\nSecond bold para" in out and "- One\n- Two" in out


def test_links_keep_their_address_but_not_twice():
    out = html_to_text('<p>Please <a href="https://example.com/reset?t=1">reset your password</a> or open '
                       '<a href="https://example.com/x">https://example.com/x</a>. <a href="javascript:alert(1)">bad</a></p>')
    assert "reset your password (https://example.com/reset?t=1)" in out
    assert out.count("https://example.com/x") == 1
    assert "javascript" not in out and "bad" in out


def test_marketing_padding_and_hidden_preheaders_are_removed():
    out = html_to_text('<div style="display:none;max-height:0">Preview text</div><p>Real‌‌͏ content­ here</p>')
    assert out == "Real content here"


def test_quoted_replies_become_quote_lines_for_the_ui_to_fold():
    out = html_to_text('<div>Thanks, agreed.</div><div class="gmail_quote"><div>On Mon, Sam wrote:</div><blockquote><p>Can we meet?</p></blockquote></div>')
    assert out.startswith("Thanks, agreed.") and "> On Mon, Sam wrote:" in out and "> > Can we meet?" in out


def test_images_show_their_alt_text_only():
    assert html_to_text('<p><img src="https://t.example/p.gif" alt="Company logo"> Welcome</p>') == "[Company logo] Welcome"


def test_clean_text_normalises_without_touching_quotes():
    assert clean_text("a  \n\n\n\n b​\xa0c\n> quoted   line") == "a\n\nb c\n> quoted   line"


def test_html_source_in_a_text_plain_part_is_converted():
    raw = "<html><body><div>Dear customer,</div><p>Your <b>order</b> shipped.</p><br></body></html>"
    assert looks_like_html(raw)
    body = extract_body({"mimeType": "multipart/alternative", "parts": [_part("text/plain", raw)]})
    assert "<" not in body and "Dear customer," in body and "Your order shipped." in body


def test_a_stub_plain_part_yields_to_the_real_html_part():
    html = "<html><body>" + "<p>The full newsletter text that matters to the reader.</p>" * 6 + "</body></html>"
    body = extract_body({"mimeType": "multipart/alternative", "parts": [_part("text/plain", "View this email in your browser"), _part("text/html", html)]})
    assert "newsletter text" in body and "View this email" not in body


def test_a_normal_plain_part_wins_over_html_and_a_lone_angle_bracket_is_not_markup():
    body = extract_body({"mimeType": "multipart/alternative", "parts": [_part("text/plain", "Is 3 < 5? Yes, and 7 > 2.\n\nThanks"), _part("text/html", "<p>Different</p>")]})
    assert body == "Is 3 < 5? Yes, and 7 > 2.\n\nThanks"
    assert not looks_like_html("a < b and c > d")
