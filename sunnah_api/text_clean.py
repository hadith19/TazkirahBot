"""Plain-text cleanup for sunnah.com dump text.

The official dump stores hadith bodies with sunnah.com markup:
``[prematn]``/``[matn]`` spans, ``[narrator id=".." tooltip=".."]name[/narrator]``
isnad annotations, and light HTML (``<p>``, links). The official API returns
mostly-HTML bodies; our custom API returns clean plain text instead (same
words, markup removed, paragraphs preserved) so it renders well in Discord
and plain HTTP clients.
"""
import html
import re

_SHORTCODE_RE = re.compile(r"""\[(?:/?[a-z]+)(?:\s+[a-z]+=(?:"[^"]*"|'[^']*'))*\]""")
_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"[ \t]+")
_BLANK_RE = re.compile(r"\n{3,}")

# Small subset of the terminology standardization the official API applies.
_EN_TERMS = (
    ("(peace_be_upon_him)", "ﷺ"),
    ("(PBUH)", "ﷺ"),
    ("(saws)", "ﷺ"),
    ("(SAW)", "ﷺ"),
    ("(saw)", "ﷺ"),
    ("peace_be_upon_him", "ﷺ"),
    ("Allah's Apostle", "Allah's Messenger ﷺ"),
    ("he Apostle of Allah", "the Messenger of Allah ﷺ"),
)


def _strip_markup(text):
    text = str(text or "").replace("\r", "")
    text = _SHORTCODE_RE.sub("", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</?p\b[^>]*>", "\n\n", text, flags=re.I)
    text = _TAG_RE.sub("", text)
    return html.unescape(text)


def _tidy(text):
    lines = [_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANK_RE.sub("\n\n", "\n".join(lines)).strip()


def cleanup_text(text, english=False):
    """Clean a hadith/chapter body to plain text (paragraphs kept)."""
    if not text:
        return ""
    out = _tidy(_strip_markup(text))
    if english:
        for old, new in _EN_TERMS:
            out = out.replace(old, new)
    return out


def cleanup_title(text, english=False):
    """Clean a chapter/book title to a single line."""
    if not text:
        return ""
    out = _SPACE_RE.sub(" ", _strip_markup(text).replace("\n", " ")).strip()
    if english:
        for old, new in _EN_TERMS:
            out = out.replace(old, new)
    return out
