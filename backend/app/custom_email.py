"""Sanitize pasted email markup and apply Sendwise send-time link policy."""
from html import escape
from urllib.parse import urlsplit
import re

import bleach
from bleach.css_sanitizer import CSSSanitizer
from bleach._vendor import html5lib

from .copy_engine import _utm_url, locked_cta_url, tag_campaign_html

TAGS = frozenset("a abbr b blockquote br caption center code col colgroup div em h1 h2 h3 h4 h5 h6 hr i img li ol p pre s small span strong sub sup table tbody td th thead tfoot tr u ul".split())
DROP_WITH_CONTENT = {"script", "style", "noscript", "iframe", "object", "embed", "svg", "math", "form", "template", "head"}
ATTRS = {
    "*": ["align", "valign", "bgcolor", "style", "lang", "dir", "width", "height"],
    "a": ["href", "title", "data-sendwise-cta"],
    "img": ["src", "alt", "border"],
    "table": ["cellspacing", "cellpadding", "border", "role"],
    "td": ["colspan", "rowspan"], "th": ["colspan", "rowspan"],
}
CSS = CSSSanitizer(allowed_css_properties=frozenset(
    "background-color border border-bottom border-top border-left border-right border-radius "
    "border-collapse border-spacing color display font-family font-size font-style font-weight "
    "height letter-spacing line-height margin margin-top margin-bottom margin-left margin-right "
    "max-width min-width padding padding-top padding-bottom padding-left padding-right "
    "text-align text-decoration text-transform vertical-align white-space width".split()))


def _serialize(document):
    return html5lib.serialize(document, tree="etree", omit_optional_tags=False,
                              quote_attr_values="always")


def _tree(source):
    return html5lib.parseFragment(source, namespaceHTMLElements=False)


def sanitize(source):
    source = (source or "").strip()
    if not source or len(source.encode("utf-8")) > 250_000:
        raise ValueError("Paste email HTML up to 250 KB.")
    # Parse before stripping so scripts and style blocks disappear with their contents.
    document = _tree(source)
    for node in list(document.iter()):
        for child in list(node):
            if not isinstance(child.tag, str) or child.tag.split("}")[-1] in DROP_WITH_CONTENT:
                node.remove(child)
    # Cleaner is not thread-safe. Build one per call.
    clean = bleach.clean(_serialize(document), tags=TAGS, attributes=ATTRS,
                         protocols={"https", "http", "mailto", "tel"},
                         strip=True, strip_comments=True, css_sanitizer=CSS)
    tree = _tree(clean)
    if not "".join(tree.itertext()).strip() and next(tree.iter("img"), None) is None:
        raise ValueError("The HTML needs some visible email content.")
    return clean


def plain_text(source):
    tree = _tree(source)
    return " ".join(" ".join(tree.itertext()).split())


def render(campaign, row, unsubscribe_url=""):
    from xml.etree.ElementTree import SubElement

    # Sanitize again at send time for stored content and older clients.
    body = _tree(sanitize(row.get("custom_html")))
    ref = row.get("ref") or f"E{row.get('stage') or 1}"
    name = campaign.title or campaign.slug
    forced = locked_cta_url(campaign.product, name, ref)
    buttons = []
    for index, link in enumerate(body.iter("a"), 1):
        href = link.get("href", "")
        try:
            parts = urlsplit(href)
        except ValueError:
            parts = urlsplit("")
        if parts.scheme not in ("mailto", "tel") and (parts.scheme not in ("http", "https") or not parts.netloc):
            link.attrib.pop("href", None)
        marker = "data-sendwise-cta" in link.attrib
        link.attrib.pop("data-sendwise-cta", None)
        style = link.get("style") or ""
        button = marker or bool(re.search(r"(?:^|;)\s*(?:background-color|border-radius)\s*:", style))
        if button or (forced and parts.netloc == urlsplit(forced).netloc and parts.path == urlsplit(forced).path):
            buttons.append(link)
        if not forced and parts.scheme in ("http", "https") and parts.netloc:
            link.set("href", _utm_url(href, name, ref, "cta", f"link_{index}"))
    if forced and not buttons:
        # A pasted email without a marked button still needs the locked product CTA.
        p = SubElement(body, "p")
        button = SubElement(p, "a", {"style": "display:inline-block;padding:12px 18px;background-color:#183870;color:#ffffff"})
        button.text = row.get("cta_label") or (
            "ডেমো বুক করুন" if (campaign.audience_options or {}).get("email_language") in ("bn", "mixed")
            else "Book a demo")
        buttons.append(button)
    for index, link in enumerate(buttons, 1):
        if forced:
            # The product destination remains locked and each button gets its own content ID.
            link.set("href", locked_cta_url(campaign.product, name, ref, position=f"custom_{index}"))
    preview = escape(str(row.get("preview_text") or ""))
    preheader = (f'<div style="display:none;max-height:0;overflow:hidden">{preview}</div>' if preview else "")
    unsub = ""
    if unsubscribe_url:
        label = "আনসাবস্ক্রাইব করুন" if (campaign.audience_options or {}).get("email_language") in ("bn", "mixed") else "Unsubscribe"
        unsub = f'<p style="font:12px Arial,sans-serif"><a href="{escape(unsubscribe_url, quote=True)}">{label}</a></p>'
    return '<!doctype html><html><head><meta charset="utf-8"></head><body>' + preheader + tag_campaign_html(_serialize(body), campaign, ref) + unsub + "</body></html>"
