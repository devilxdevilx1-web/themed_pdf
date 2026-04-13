"""
renderer/html_builder.py
------------------------
Converts AI-transformed text (with <ornate>, <dropcap>, <title>, <separator>
tags) into fully-styled HTML ready for PDF rendering or browser preview.

Responsibilities:
  - Parse custom XML-like tags from the LLM output
  - Wrap content in semantic HTML elements
  - Inject the theme CSS (delegated to theme_engine)
  - Handle fallback rendering for malformed tag output
  - Produce self-contained HTML (all CSS inline / in <style> block)
"""

from __future__ import annotations

import html
import re
import textwrap
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from renderer.theme_engine import ThemeEngine, ThemeConfig, HistoricTheme


# ---------------------------------------------------------------------------
# LLM output sanitiser
# ---------------------------------------------------------------------------

_ALLOWED_TAGS = {
    "dropcap", "ornate", "title", "subtitle",
    "separator", "verse", "emphasis", "seal",
}

_TAG_REMAP: dict[str, str] = {
    "section":    "", "para":       "", "paragraph":  "",
    "marginnote": "", "margin":     "", "note":        "",
    "header":     "title",  "heading":  "title",
    "h1":         "title",  "h2":       "subtitle",   "h3": "subtitle",
    "italic":     "emphasis", "em":     "emphasis",
    "bold":       "ornate",  "strong":  "ornate",
    "decoration": "ornate",  "ornament":"ornate",
    "cap":        "dropcap", "divider": "separator",
    "rule":       "separator", "hr":    "separator",
    "quote":      "verse",  "blockquote":"verse",     "poem":"verse",
    "stamp":      "seal",   "sigil":   "seal",
}


def sanitise_llm_output(raw: str) -> str:
    """
    Clean LLM output before parsing.

    Strategy:
      1. Atomically normalise <separator>SYMBOL</separator> blocks first
         (before any tag stripping can corrupt them).
      2. Remap known rogue tags to allowed equivalents.
      3. Strip any remaining unknown tags (unwrap — keep inner text).
      4. Final cleanup.
    """
    text = raw

    # ── Step 1: Atomically handle separator tags ──────────────────────────
    # Replace entire <separator>...</separator> blocks in one pass,
    # preserving any symbol content inside.
    def _fix_separator(m: re.Match) -> str:
        content = m.group(1).strip()
        return f"<separator>{content}</separator>" if content else "<separator/>"

    text = re.sub(
        r"<separator\s*>(.*?)</separator>",
        _fix_separator,
        text, flags=re.IGNORECASE | re.DOTALL,
    )
    # Bare <separator> with no closing tag → self-closing
    text = re.sub(r"<separator\s*/>", "<separator/>", text, flags=re.IGNORECASE)
    text = re.sub(r"<separator\s*>(?!.*?</separator>)", "<separator/>",
                  text, flags=re.IGNORECASE | re.DOTALL)

    # ── Step 2: Remap known rogue tags ────────────────────────────────────
    for rogue, replacement in _TAG_REMAP.items():
        if replacement:
            text = re.sub(rf"<{rogue}(\s[^>]*)?>", f"<{replacement}>",
                          text, flags=re.IGNORECASE)
            text = re.sub(rf"</{rogue}>", f"</{replacement}>",
                          text, flags=re.IGNORECASE)
        else:
            # Strip opening and closing tag but keep inner text (unwrap)
            text = re.sub(rf"<{rogue}(\s[^>]*)?>", "", text, flags=re.IGNORECASE)
            text = re.sub(rf"</{rogue}>", "", text, flags=re.IGNORECASE)

    # ── Step 3: Strip any remaining unknown tags ──────────────────────────
    # Matches both opening <tag> and closing </tag>.
    # Keeps the tag if its name is in _ALLOWED_TAGS, strips it otherwise.
    def _strip_unknown(m: re.Match) -> str:
        tag_name = re.match(r"</?([a-zA-Z][a-zA-Z0-9_-]*)", m.group(0))
        if tag_name and tag_name.group(1).lower() in _ALLOWED_TAGS:
            return m.group(0)   # allowed — keep
        return ""               # unknown — strip tag, text flows through

    text = re.sub(
        r"</?[a-zA-Z][a-zA-Z0-9_-]*(?:\s[^>]*)?>",
        _strip_unknown,
        text,
    )

    # ── Step 4: Final cleanup ─────────────────────────────────────────────
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

class NodeType(Enum):
    TEXT        = "text"
    DROPCAP     = "dropcap"
    ORNATE      = "ornate"
    TITLE       = "title"
    SUBTITLE    = "subtitle"
    SEPARATOR   = "separator"
    PARAGRAPH   = "paragraph"
    VERSE       = "verse"
    EMPHASIS    = "emphasis"
    SEAL        = "seal"


@dataclass
class DocumentNode:
    """Represents one logical chunk of the document."""
    node_type: NodeType
    content: str
    attributes: dict = field(default_factory=dict)

    def __repr__(self) -> str:
        preview = self.content[:40].replace("\n", " ")
        return f"DocumentNode({self.node_type.value!r}, {preview!r})"


# ---------------------------------------------------------------------------
# Tag parser
# ---------------------------------------------------------------------------

# Tags the LLM is prompted to produce
_TAG_PATTERNS: list[tuple[str, NodeType]] = [
    (r"<dropcap>(.*?)</dropcap>",   NodeType.DROPCAP),
    (r"<ornate>(.*?)</ornate>",     NodeType.ORNATE),
    (r"<title>(.*?)</title>",       NodeType.TITLE),
    (r"<subtitle>(.*?)</subtitle>", NodeType.SUBTITLE),
    (r"<separator\s*/>",            NodeType.SEPARATOR),
    (r"<separator>(.*?)</separator>", NodeType.SEPARATOR),
    (r"<verse>(.*?)</verse>",       NodeType.VERSE),
    (r"<emphasis>(.*?)</emphasis>", NodeType.EMPHASIS),
    (r"<seal>(.*?)</seal>",         NodeType.SEAL),
]

# Compile once
_COMPILED_TAGS = [
    (re.compile(pattern, re.DOTALL | re.IGNORECASE), node_type)
    for pattern, node_type in _TAG_PATTERNS
]

# Master splitter: splits on any recognised tag
_ALL_TAGS_PATTERN = re.compile(
    r"(<dropcap>.*?</dropcap>"
    r"|<ornate>.*?</ornate>"
    r"|<title>.*?</title>"
    r"|<subtitle>.*?</subtitle>"
    r"|<separator\s*/>"
    r"|<separator>.*?</separator>"
    r"|<verse>.*?</verse>"
    r"|<emphasis>.*?</emphasis>"
    r"|<seal>.*?</seal>)",
    re.DOTALL | re.IGNORECASE,
)


def parse_tagged_text(raw: str) -> list[DocumentNode]:
    """
    Parse a string that may contain LLM-generated tags into a list of
    DocumentNode objects preserving document order.

    Automatically sanitises the input first to strip/remap rogue tags.
    After parsing, merges standalone <dropcap> single-letter nodes with
    the immediately following paragraph so the drop cap and its text
    are rendered as one cohesive paragraph.
    """
    # Always sanitise before parsing — this is the defensive gate
    raw = sanitise_llm_output(raw)

    nodes: list[DocumentNode] = []
    segments = _ALL_TAGS_PATTERN.split(raw)

    for segment in segments:
        segment = segment.strip()
        if not segment:
            continue

        matched = False
        for pattern, node_type in _COMPILED_TAGS:
            m = pattern.fullmatch(segment)
            if m:
                content = m.group(1) if m.lastindex else ""
                nodes.append(DocumentNode(node_type=node_type, content=content.strip()))
                matched = True
                break

        if not matched:
            # Plain text — split into paragraphs
            for para in _split_paragraphs(segment):
                if para:
                    nodes.append(DocumentNode(node_type=NodeType.PARAGRAPH, content=para))

    # --- Post-process: merge lone dropcap letters with following content ---
    # When LLM writes <dropcap>T</dropcap>\nhe king summoned...
    # the "T" and "he king summoned..." end up as two separate nodes.
    # Merge them into one cohesive dropcap paragraph.
    merged: list[DocumentNode] = []
    i = 0
    while i < len(nodes):
        node = nodes[i]
        if (
            node.node_type == NodeType.DROPCAP
            and len(node.content.strip()) <= 2     # lone letter only
            and i + 1 < len(nodes)
            and nodes[i + 1].node_type in (
                NodeType.PARAGRAPH, NodeType.TEXT,
                NodeType.ORNATE, NodeType.EMPHASIS,
            )
        ):
            # Absorb all immediately following non-structural nodes
            # until we hit a title/separator/verse/seal/another dropcap
            dropcap_letter = node.content.strip()
            j = i + 1
            parts = []
            while j < len(nodes) and nodes[j].node_type in (
                NodeType.PARAGRAPH, NodeType.TEXT,
                NodeType.ORNATE, NodeType.EMPHASIS,
            ):
                parts.append(nodes[j].content)
                j += 1

            following_text = " ".join(parts)

            # Key fix: if the LLM split "Among" as "A" + "mong ...",
            # rejoin without a space so the word is intact.
            # Detect: dropcap letter is a single char, following text
            # starts with lowercase (continuation of same word).
            if (
                len(dropcap_letter) == 1
                and following_text
                and following_text[0].islower()
            ):
                combined = dropcap_letter + following_text
            else:
                combined = dropcap_letter + " " + following_text if following_text else dropcap_letter

            merged.append(DocumentNode(node_type=NodeType.DROPCAP, content=combined.strip()))
            i = j
        else:
            merged.append(node)
            i += 1

    return merged

    return nodes


def _split_paragraphs(text: str) -> list[str]:
    """Split text on blank lines to produce paragraph chunks."""
    paragraphs = re.split(r"\n\s*\n", text)
    return [p.strip() for p in paragraphs if p.strip()]


# ---------------------------------------------------------------------------
# HTML Builder
# ---------------------------------------------------------------------------

class HTMLBuilder:
    """
    Converts a list of DocumentNodes (or raw tagged text) into a complete
    self-contained HTML document.

    Usage::

        builder = HTMLBuilder(theme=HistoricTheme())
        html_str = builder.build(tagged_text)
    """

    def __init__(
        self,
        theme: Optional[ThemeConfig] = None,
        title: str = "Manuscript",
        page_width_mm: int = 210,
    ) -> None:
        self.theme = theme or HistoricTheme()
        self.title = title
        self.page_width_mm = page_width_mm
        self._engine = ThemeEngine(self.theme)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build(self, raw_text: str) -> str:
        """Full pipeline: raw tagged text → complete HTML string."""
        nodes = parse_tagged_text(raw_text)
        body_html = self._render_nodes(nodes)
        return self._wrap_document(body_html)

    def build_from_nodes(self, nodes: list[DocumentNode]) -> str:
        """Alternative entry point when nodes are pre-parsed."""
        body_html = self._render_nodes(nodes)
        return self._wrap_document(body_html)

    def build_preview_snippet(self, raw_text: str) -> str:
        """
        Returns just the inner <body> content (no <html>/<head>), suitable
        for embedding in a Streamlit st.components.html() call.
        Inlines a <style> block at the top.
        """
        nodes = parse_tagged_text(raw_text)
        body_html = self._render_nodes(nodes)
        css = self._engine.get_full_css(inline_fonts=False)
        return f"<style>{css}</style>\n<div class='manuscript-root'>{body_html}</div>"

    # ------------------------------------------------------------------
    # Node renderers
    # ------------------------------------------------------------------

    def _render_nodes(self, nodes: list[DocumentNode]) -> str:
        parts: list[str] = []
        prev_type: Optional[NodeType] = None

        for node in nodes:
            rendered = self._render_node(node, prev_type)
            if rendered:
                parts.append(rendered)
            prev_type = node.node_type

        return "\n".join(parts)

    def _render_node(self, node: DocumentNode, prev_type: Optional[NodeType]) -> str:
        dispatch = {
            NodeType.TITLE:     self._render_title,
            NodeType.SUBTITLE:  self._render_subtitle,
            NodeType.DROPCAP:   self._render_dropcap,
            NodeType.ORNATE:    self._render_ornate,
            NodeType.SEPARATOR: self._render_separator,
            NodeType.PARAGRAPH: self._render_paragraph,
            NodeType.VERSE:     self._render_verse,
            NodeType.EMPHASIS:  self._render_emphasis,
            NodeType.SEAL:      self._render_seal,
            NodeType.TEXT:      self._render_paragraph,
        }
        renderer = dispatch.get(node.node_type, self._render_paragraph)
        return renderer(node)

    # --- Individual tag renderers ---

    def _render_title(self, node: DocumentNode) -> str:
        escaped = html.escape(node.content)
        return (
            '<div class="manuscript-title-block">\n'
            f'  <h1 class="manuscript-title">{escaped}</h1>\n'
            '  <div class="title-rule"><span>⚜</span></div>\n'
            '</div>'
        )

    def _render_subtitle(self, node: DocumentNode) -> str:
        escaped = html.escape(node.content)
        return f'<h2 class="manuscript-subtitle">{escaped}</h2>'

    def _render_dropcap(self, node: DocumentNode) -> str:
        """
        Renders the first-paragraph drop cap.

        After the dropcap merge in parse_tagged_text(), node.content holds
        the full first paragraph: first_letter + rest_of_text.
        We render the first character as a large floated drop cap and the
        remainder flows naturally beside it.
        """
        content = node.content
        if not content:
            return ""

        first_char = html.escape(content[0])
        # Process the rest for inline ornate / **bold** markup
        rest_raw = content[1:] if len(content) > 1 else ""
        rest = self._inline_ornate(rest_raw)

        return (
            '<p class="manuscript-paragraph dropcap-para">'
            f'<span class="dropcap">{first_char}</span>'
            f'{rest}'
            '</p>'
        )

    def _render_ornate(self, node: DocumentNode) -> str:
        escaped = html.escape(node.content)
        return f'<span class="ornate-word">{escaped}</span>'

    def _render_separator(self, node: DocumentNode) -> str:
        symbol = node.content if node.content else self.theme.separator_symbol
        escaped = html.escape(symbol)
        return (
            '<div class="separator-block">'
            f'<span class="separator-symbol">{escaped}</span>'
            '</div>'
        )

    def _render_paragraph(self, node: DocumentNode) -> str:
        # Apply inline ornate styling to words enclosed in ** ** (Markdown bold)
        # and also handle any residual <ornate> tags inside paragraphs
        content = self._inline_ornate(node.content)
        return f'<p class="manuscript-paragraph">{content}</p>'

    def _render_verse(self, node: DocumentNode) -> str:
        lines = node.content.split("\n")
        line_html = "".join(
            f'<span class="verse-line">{html.escape(ln)}</span><br/>'
            for ln in lines if ln.strip()
        )
        return f'<div class="verse-block">{line_html}</div>'

    def _render_emphasis(self, node: DocumentNode) -> str:
        escaped = html.escape(node.content)
        return f'<em class="manuscript-emphasis">{escaped}</em>'

    def _render_seal(self, node: DocumentNode) -> str:
        escaped = html.escape(node.content)
        return (
            '<div class="seal-block">'
            f'<span class="seal-text">{escaped}</span>'
            '</div>'
        )

    # ------------------------------------------------------------------
    # Inline processing helpers
    # ------------------------------------------------------------------

    def _inline_ornate(self, text: str) -> str:
        """
        Process inline markup inside paragraphs:
          - **word** → ornate span
          - residual <ornate> tags
          - plain text is HTML-escaped
        """
        # First escape everything, then unescape our known safe patterns
        # Strategy: split on bold markers and ornate tags together
        combined = re.compile(
            r"(\*\*(.+?)\*\*|<ornate>(.+?)</ornate>)",
            re.DOTALL | re.IGNORECASE,
        )

        result_parts: list[str] = []
        last_end = 0

        for m in combined.finditer(text):
            # Escape the plain text before this match
            plain = text[last_end:m.start()]
            result_parts.append(html.escape(plain))

            # Extract the word to make ornate
            word = m.group(2) or m.group(3) or ""
            result_parts.append(
                f'<span class="ornate-word">{html.escape(word)}</span>'
            )
            last_end = m.end()

        # Remaining tail
        result_parts.append(html.escape(text[last_end:]))
        return "".join(result_parts)

    # ------------------------------------------------------------------
    # Document wrapper
    # ------------------------------------------------------------------

    def _wrap_document(self, body_html: str) -> str:
        css = self._engine.get_full_css(inline_fonts=True)
        escaped_title = html.escape(self.title)

        return textwrap.dedent(f"""\
            <!DOCTYPE html>
            <html lang="en">
            <head>
              <meta charset="UTF-8" />
              <meta name="viewport" content="width=device-width, initial-scale=1.0" />
              <title>{escaped_title}</title>
              <style>
            {css}
              </style>
            </head>
            <body>
              <div class="manuscript-root">
                <div class="manuscript-outer-border">
                  <div class="manuscript-inner-border">
                    <div class="manuscript-content">
                      {body_html}
                    </div>
                  </div>
                </div>
              </div>
            </body>
            </html>
        """)


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------

def build_html(
    raw_text: str,
    title: str = "Manuscript",
    theme: Optional[ThemeConfig] = None,
) -> str:
    """
    Module-level convenience function.

    Args:
        raw_text: LLM-output string with optional tag markup.
        title:    Document title used in <title> and the H1 fallback.
        theme:    ThemeConfig instance; defaults to HistoricTheme().

    Returns:
        Complete HTML string.
    """
    builder = HTMLBuilder(theme=theme, title=title)
    return builder.build(raw_text)


def build_preview_snippet(raw_text: str, theme: Optional[ThemeConfig] = None) -> str:
    """Return embeddable HTML snippet (no full document wrapper)."""
    builder = HTMLBuilder(theme=theme)
    return builder.build_preview_snippet(raw_text)