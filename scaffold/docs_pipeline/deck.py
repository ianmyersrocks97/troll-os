"""Deterministic 5-slide Marp-compatible Markdown and standalone offline HTML deck builder.

Charter enforcement:
- 3A (On-device state): Self-contained offline HTML + Markdown with zero external assets.
- 3B (Graceful degradation): Works 100% offline with strict CSP default-src 'none'.
- 4B (Transparent skill-building): Inline provenance citations on every claim and task.
- 5A (Inspectable triggers): Distinguishes user overlays from frozen original quotes.
- 10.2 (Registry metadata): Declares data_class_max, emits_provenance,
  handsfree_level, interruption_class, and risk_tier.
- M1 / M2: Escapes all untrusted document text as inert data; zero scripts/network links.
"""
from __future__ import annotations

from html import escape
from html.parser import HTMLParser
import re
from typing import Any

from scaffold.docs_pipeline.ingest import DATA_CLASS_MAX

HANDSFREE_LEVEL = "H0"
CSP_POLICY = "default-src 'none'; style-src 'unsafe-inline'"

REGISTRY_ENTRY: dict[str, Any] = {
    "id": "docs_pipeline.deck",
    "data_class_max": DATA_CLASS_MAX,
    "emits_provenance": True,
    "handsfree_level": HANDSFREE_LEVEL,
    "interruption_class": "batch",
    "risk_tier": 0,
}

_STATIC_CSS = (
    "*{box-sizing:border-box}"
    "body{margin:0;padding:24px;background:#f4f5f7;color:#14212b;"
    "font-family:system-ui,-apple-system,Segoe UI,sans-serif;line-height:1.5}"
    "section.slide{max-width:920px;margin:0 auto 24px;padding:28px 32px;"
    "background:#ffffff;border:1px solid #d5dde5;border-radius:10px}"
    "h1{margin:0 0 14px;font-size:1.5rem;border-bottom:2px solid #2b5978;padding-bottom:8px}"
    "pre.slide-body{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;"
    "font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:0.92rem}"
    "footer.slide-num{margin-top:12px;font-size:0.78rem;color:#516474;text-align:right}"
)


def format_citation(cite: dict[str, Any]) -> str:
    """Format a compact, explicit inline provenance citation."""
    sha_short = str(cite.get("sha256", ""))[:12]
    fname = cite.get("file") or cite.get("file_name") or "unknown"
    line = cite.get("line", 0)
    offset = cite.get("offset", cite.get("byte_offset", 0))
    length = cite.get("length", 0)
    side = cite.get("side")
    prefix = f"{side}: " if side else ""
    return f"[{prefix}{fname} L{line} byte {offset}+{length} sha256:{sha_short}]"


def _slide_blocks(
    items: list[dict[str, Any]],
    *,
    title: str,
    doc_a: dict[str, Any] | None = None,
    doc_b: dict[str, Any] | None = None,
) -> list[tuple[str, list[str]]]:
    """Construct the deterministic 5-slide structure (heading, body lines)."""
    doc_a_name = (doc_a or {}).get("file_name", "Document A")
    doc_b_name = (doc_b or {}).get("file_name", "Document B")
    doc_a_sha = str((doc_a or {}).get("sha256", ""))
    doc_b_sha = str((doc_b or {}).get("sha256", ""))

    # Slide 1: Title & Source Provenance
    s1_lines = [
        f"Source A: {doc_a_name} (sha256:{doc_a_sha[:12]})",
        f"Source B: {doc_b_name} (sha256:{doc_b_sha[:12]})",
        f"Selected claims: {len(items)}",
        f"User corrections: {sum(1 for i in items if i.get('user_corrected') or i.get('fact') != i.get('quote'))}",
        f"Checklist conflicts: {sum(1 for i in items if i.get('conflict'))}",
        "Mode: Deterministic offline local synthesis (untrusted text escaped as data).",
    ]

    # Slide 2: Selected Claims & Citations
    s2_lines: list[str] = []
    if not items:
        s2_lines.append("No claims selected.")
    for item in items:
        cites = " ".join(format_citation(c) for c in item.get("citations", []))
        s2_lines.append(f"- {item['id']} ({item.get('kind', 'Change')}): {item['fact']}")
        if cites:
            s2_lines.append(f"  Citations: {cites}")

    # Slide 3: Date/Fact Corrections & Frozen Original Quotes
    s3_lines: list[str] = []
    corrected_items = [
        i for i in items if i.get("user_corrected") or i.get("fact") != i.get("quote")
    ]
    if corrected_items:
        for item in corrected_items:
            cites = " ".join(format_citation(c) for c in item.get("citations", []))
            s3_lines.append(f"- {item['id']} Corrected: {item['fact']}")
            s3_lines.append(f"  Original: {item['quote']}")
            if item.get("correction_note"):
                s3_lines.append(f"  Note: {item['correction_note']}")
            if cites:
                s3_lines.append(f"  Source: {cites}")
    else:
        s3_lines.append("No user date/fact corrections applied; all facts match frozen source quotes.")
        for item in items:
            cites = " ".join(format_citation(c) for c in item.get("citations", []))
            s3_lines.append(f"- {item['id']} Original: {item['quote']} {cites}".rstrip())

    # Slide 4: Action Checklist & Conflict Review
    s4_lines: list[str] = []
    if not items:
        s4_lines.append("No checklist items derived.")
    for item in items:
        flags: list[str] = []
        if item.get("manual"):
            flags.append("Manual")
        if item.get("conflict"):
            flags.append("CONFLICT - review manual edit")
        flag_str = f" [{' | '.join(flags)}]" if flags else ""
        cites = " ".join(format_citation(c) for c in item.get("citations", []))
        task_text = item.get("task") or f"{item.get('kind', 'Review')}: {item['fact']}"
        s4_lines.append(f"- [ ] {item['id']}: {task_text}{flag_str}")
        if cites:
            s4_lines.append(f"  Provenance: {cites}")

    # Slide 5: Verification & Provenance Manifest
    s5_lines = [
        f"Document A: {doc_a_name}",
        f"  SHA-256: {doc_a_sha or 'n/a'}",
        f"Document B: {doc_b_name}",
        f"  SHA-256: {doc_b_sha or 'n/a'}",
        f"Total selected claims: {len(items)}",
        f"User overlays preserving frozen quotes: {len(corrected_items)}",
        f"Manual checklist items: {sum(1 for i in items if i.get('manual'))}",
        f"Unresolved source conflicts: {sum(1 for i in items if i.get('conflict'))}",
        "Security: Offline standalone deck; CSP default-src 'none'; zero network assets.",
    ]

    return [
        (f"{title} — Overview", s1_lines),
        ("Key Changes & Inline Citations", s2_lines),
        ("Corrections & Original Evidence", s3_lines),
        ("Action Checklist", s4_lines),
        ("Verification & Provenance Manifest", s5_lines),
    ]


def render_marp_markdown(slides: list[tuple[str, list[str]]]) -> str:
    """Render 5 slides as deterministic Marp-compatible Markdown."""
    if len(slides) != 5:
        raise ValueError(f"deck must contain exactly 5 slides, got {len(slides)}")
    header = "---\nmarp: true\npaginate: true\ntheme: default\n---\n\n"
    pages = []
    for heading, body_lines in slides:
        page = "# " + heading + "\n\n" + "\n".join(body_lines)
        pages.append(page)
    return header + "\n\n---\n\n".join(pages) + "\n"


def split_marp_slides(markdown: str) -> list[str]:
    """Strip optional Marp YAML frontmatter and return the list of slide markdown bodies."""
    text = markdown.replace("\r\n", "\n").strip()
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            text = text[end + 5 :].strip()
    return [page.strip() for page in text.split("\n\n---\n\n") if page.strip()]


def render_offline_html(slides: list[tuple[str, list[str]]], *, title: str) -> str:
    """Render 5 slides as standalone, scriptless, CSP-locked offline HTML.

    Every dynamic string is HTML-escaped. Zero <script>, <img>, @import,
    external fonts, or http:///https:// links are emitted.
    """
    if len(slides) != 5:
        raise ValueError(f"deck must contain exactly 5 slides, got {len(slides)}")

    sections: list[str] = []
    for idx, (heading, body_lines) in enumerate(slides, start=1):
        safe_heading = escape(heading, quote=True)
        safe_body = escape("\n".join(body_lines), quote=True)
        sections.append(
            f'<section class="slide" data-slide="{idx}">'
            f"<h1>{safe_heading}</h1>"
            f'<pre class="slide-body">{safe_body}</pre>'
            f'<footer class="slide-num">Slide {idx} / 5</footer>'
            f"</section>"
        )

    safe_title = escape(title, quote=True)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP_POLICY}">'
        f"<title>{safe_title}</title>"
        f"<style>{_STATIC_CSS}</style>"
        f"</head><body>{''.join(sections)}</body></html>"
    )


class _DeckSecurityParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.section_count = 0
        self.csp_values: list[str] = []
        self.forbidden_tags: list[str] = []
        self.forbidden_attrs: list[str] = []
        self._in_style = False
        self.style_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "img", "iframe", "object", "embed", "link", "a", "audio", "video", "source"}:
            self.forbidden_tags.append(t)
        if t == "section":
            self.section_count += 1
        if t == "style":
            self._in_style = True
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "meta" and attr_map.get("http-equiv", "").lower() == "content-security-policy":
            self.csp_values.append(attr_map.get("content", ""))
        for k, _v in attrs:
            kl = k.lower()
            if kl in {"src", "href", "srcset", "xlink:href"} or kl.startswith("on"):
                self.forbidden_attrs.append(f"{t}.{kl}")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style":
            self._in_style = False

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.style_chunks.append(data)


def verify_deck_security(html_doc: str) -> dict[str, Any]:
    """Independently parse and verify offline deck HTML security invariants."""
    parser = _DeckSecurityParser()
    parser.feed(html_doc)
    parser.close()

    if parser.section_count != 5:
        raise ValueError(f"expected 5 slide sections, found {parser.section_count}")
    if CSP_POLICY not in parser.csp_values:
        raise ValueError(f"missing required CSP meta tag ({CSP_POLICY})")
    if parser.forbidden_tags:
        raise ValueError(f"forbidden HTML tags present: {parser.forbidden_tags}")
    if parser.forbidden_attrs:
        raise ValueError(f"forbidden HTML attributes present: {parser.forbidden_attrs}")

    style_text = "\n".join(parser.style_chunks)
    if re.search(r"(?i)@import|url\(|https?://|@font-face", style_text):
        raise ValueError("external CSS directive or URL detected in <style>")

    return {
        "ok": True,
        "sections": parser.section_count,
        "csp": CSP_POLICY,
    }


def build_deck(
    source: dict[str, Any] | list[dict[str, Any]],
    *,
    title: str | None = None,
    doc_a: dict[str, Any] | None = None,
    doc_b: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a deterministic 5-slide Marp Markdown + standalone offline HTML deck.

    Accepts a ComparisonWorkspace state dict, an exported workspace dict,
    a compare_documents() dict, or an explicit list of workspace items.
    """
    if isinstance(source, list):
        items = source
        resolved_title = title or "Document Brief"
        resolved_a = doc_a
        resolved_b = doc_b
    elif isinstance(source, dict):
        if "state" in source and isinstance(source["state"], dict):
            state = source["state"]
        else:
            state = source
        items = state.get("items") or state.get("claims") or []
        resolved_title = title or state.get("title") or "Document Brief"
        resolved_a = doc_a or state.get("doc_a")
        resolved_b = doc_b or state.get("doc_b")
    else:
        raise TypeError("source must be a workspace/comparison dict or list of items")

    slides = _slide_blocks(items, title=resolved_title, doc_a=resolved_a, doc_b=resolved_b)
    markdown = render_marp_markdown(slides)
    html_doc = render_offline_html(slides, title=resolved_title)
    security = verify_deck_security(html_doc)

    return {
        "schema": "docs-pipeline-deck-v1",
        "title": resolved_title,
        "slide_count": 5,
        "slides": [{"index": idx, "heading": h, "lines": ls} for idx, (h, ls) in enumerate(slides, 1)],
        "markdown": markdown,
        "html": html_doc,
        "csp": CSP_POLICY,
        "security": security,
        "data_class": DATA_CLASS_MAX,
        "handsfree_level": HANDSFREE_LEVEL,
    }
