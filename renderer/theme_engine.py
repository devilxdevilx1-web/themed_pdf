"""
renderer/theme_engine.py
------------------------
Owns the complete visual identity of each theme.

Responsibilities:
  - Define ThemeConfig as a pure data class (no rendering logic)
  - Provide concrete theme presets (HistoricTheme, etc.)
  - ThemeEngine: generates full CSS from a ThemeConfig
  - Handle @font-face declarations (Google Fonts fallback + local font paths)
  - Support future themes by subclassing ThemeConfig

Design principle:
  All colour/font/spacing decisions live HERE.  Nothing else should
  hard-code visual values.
"""

from __future__ import annotations

import base64
import os
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Asset paths
# ---------------------------------------------------------------------------

_ASSETS_DIR = Path(__file__).parent / "assets"
_FONTS_DIR  = _ASSETS_DIR / "fonts"
_TEXTURES_DIR = _ASSETS_DIR / "textures"


# ---------------------------------------------------------------------------
# Theme configuration dataclass
# ---------------------------------------------------------------------------

@dataclass
class ThemeConfig:
    """
    Pure data object describing every visual property of a theme.
    Extend this class to create new themes without touching rendering code.
    """
    # Identity
    theme_id:   str = "base"
    theme_name: str = "Base Theme"

    # Colours (CSS colour strings)
    bg_color:          str = "#FFFFFF"
    text_color:        str = "#000000"
    title_color:       str = "#000000"
    subtitle_color:    str = "#333333"
    ornate_color:      str = "#8B0000"
    dropcap_color:     str = "#8B0000"
    separator_color:   str = "#555555"
    border_color:      str = "#888888"
    border_inner_color:str = "#AAAAAA"
    emphasis_color:    str = "#444444"
    verse_color:       str = "#2A2A2A"
    seal_color:        str = "#8B0000"
    link_color:        str = "#000080"

    # Typography
    body_font_family:     str = "Georgia, 'Times New Roman', serif"
    title_font_family:    str = "Georgia, 'Times New Roman', serif"
    dropcap_font_family:  str = "Georgia, 'Times New Roman', serif"
    ornate_font_family:   str = "Georgia, 'Times New Roman', serif"
    verse_font_family:    str = "Georgia, 'Times New Roman', serif"

    body_font_size:    str = "13pt"
    title_font_size:   str = "26pt"
    subtitle_font_size:str = "18pt"
    dropcap_font_size: str = "5em"
    ornate_font_size:  str = "1em"

    line_height:       str = "1.9"
    letter_spacing:    str = "0.03em"
    word_spacing:      str = "0.05em"
    paragraph_indent:  str = "2em"

    # Layout
    page_padding:      str = "48pt 52pt 52pt 52pt"
    content_max_width: str = "680px"
    outer_border_width:str = "12px"
    inner_border_width:str = "3px"
    border_style:      str = "double"
    inner_border_style:str = "solid"
    border_radius:     str = "4px"
    outer_padding:     str = "20px"
    inner_padding:     str = "16px"

    # Separator
    separator_symbol:  str = "⚔ ✦ ⚔"
    separator_font_size: str = "1.2em"
    separator_margin:  str = "24pt 0"

    # Decorative
    parchment_texture: bool = False
    texture_file:      Optional[str] = None   # relative to assets/textures/
    texture_opacity:   float = 0.15

    # Drop cap specifics
    dropcap_float:     str = "left"
    dropcap_line_height: str = "0.75"
    dropcap_margin:    str = "6px 6px 0 0"
    dropcap_padding:   str = "4px 2px 0 0"

    # Page-break hints (PDF)
    avoid_break_inside_para: bool = True
    orphans: int = 3
    widows:  int = 3

    # Extra CSS injected verbatim (escape hatch for advanced customisation)
    extra_css: str = ""

    # Google Fonts URL (used when local fonts are unavailable)
    google_fonts_url: Optional[str] = None

    # Local font file mappings  {family_name: filename_in_assets/fonts/}
    local_fonts: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Concrete theme presets
# ---------------------------------------------------------------------------

def HistoricTheme() -> ThemeConfig:
    """
    The primary 'Historic Manuscript' theme.
    Parchment tones, dark crimson accents, ornate medieval typography.
    """
    return ThemeConfig(
        theme_id   = "historic",
        theme_name = "Historic Manuscript",

        # Parchment palette
        bg_color          = "#F5E6C8",
        text_color        = "#2C1A0E",
        title_color       = "#5C1A00",
        subtitle_color    = "#6B3322",
        ornate_color      = "#8B0000",
        dropcap_color     = "#6B0000",
        separator_color   = "#7A4A2A",
        border_color      = "#8B5E3C",
        border_inner_color= "#C8A96E",
        emphasis_color    = "#3D1C02",
        verse_color       = "#3A2010",
        seal_color        = "#8B0000",

        # Typography — serif / medieval feel
        body_font_family    = "'IM Fell English', 'Palatino Linotype', Palatino, Georgia, serif",
        title_font_family   = "'UnifrakturMaguntia', 'IM Fell English', 'Palatino Linotype', Georgia, serif",
        dropcap_font_family = "'UnifrakturMaguntia', 'IM Fell English', Georgia, serif",
        ornate_font_family  = "'IM Fell English', Palatino, Georgia, serif",
        verse_font_family   = "'IM Fell English', Palatino, Georgia, serif",

        body_font_size    = "13.5pt",
        title_font_size   = "30pt",
        subtitle_font_size= "19pt",
        line_height       = "1.95",
        letter_spacing    = "0.04em",
        word_spacing      = "0.06em",
        paragraph_indent  = "2.2em",

        # Layout
        page_padding      = "50pt 56pt 56pt 56pt",
        content_max_width = "720px",
        outer_border_width= "14px",
        inner_border_width= "3px",
        border_style      = "double",
        outer_padding     = "22px",
        inner_padding     = "18px",

        # Decoration
        separator_symbol  = "⚔ ✦ ⚔",
        separator_font_size= "1.3em",

        parchment_texture = True,
        texture_file      = "parchment.png",
        texture_opacity   = 0.18,

        # Drop cap
        dropcap_font_size   = "5.5em",
        dropcap_line_height = "0.72",
        dropcap_margin      = "8px 8px 0 0",
        dropcap_padding     = "6px 3px 0 0",

        # Web fonts (loaded inline for offline use if available, else CDN)
        google_fonts_url = (
            "https://fonts.googleapis.com/css2?"
            "family=IM+Fell+English:ital@0;1"
            "&family=UnifrakturMaguntia"
            "&display=swap"
        ),

        extra_css = """
/* ── Scriptorium Historic Theme — Extra Details ── */

/* Title flanking ornaments */
.manuscript-title::before,
.manuscript-title::after {
    content: " ✦ ";
    font-family: serif;
    font-size: 0.55em;
    vertical-align: middle;
    color: #C8A96E;
    letter-spacing: 0.2em;
}

/* Title rule separator line */
.title-rule {
    text-align: center;
    color: #8B5E3C;
    font-size: 1.1em;
    letter-spacing: 0.5em;
    margin: 0.2em 0 0.6em;
}

/* Paragraph spacing after title */
.manuscript-title-block + .manuscript-paragraph,
.manuscript-title-block + .dropcap-para {
    margin-top: 0.4em;
}

/* Separator ornament styling */
.separator-block {
    font-family: 'IM Fell English SC', Georgia, serif;
    font-variant: small-caps;
    letter-spacing: 0.5em;
}

/* Seal border */
.seal-block {
    border: 1px solid #C8A96E;
    border-radius: 2px;
    padding: 0.5em 1em;
    margin: 1.5em 3em;
    text-align: center;
    background: rgba(139, 94, 60, 0.04);
}
""",
    )


def ParchmentLightTheme() -> ThemeConfig:
    """Lighter variant with cream background for high-contrast printing."""
    base = HistoricTheme()
    base.theme_id   = "parchment_light"
    base.theme_name = "Parchment Light"
    base.bg_color   = "#FFF8E7"
    base.text_color = "#1A0A00"
    return base


def DarkScrollTheme() -> ThemeConfig:
    """Dark-background 'night scroll' variant."""
    base = HistoricTheme()
    base.theme_id   = "dark_scroll"
    base.theme_name = "Dark Scroll"
    base.bg_color          = "#1A1008"
    base.text_color        = "#E8D5A3"
    base.title_color       = "#D4A84B"
    base.subtitle_color    = "#C8986A"
    base.ornate_color      = "#D4A84B"
    base.dropcap_color     = "#D4A84B"
    base.separator_color   = "#A07040"
    base.border_color      = "#6B4A20"
    base.border_inner_color= "#8B6530"
    base.verse_color       = "#C8B896"
    base.seal_color        = "#D4A84B"
    base.parchment_texture = False
    return base


# Registry of all available themes
THEME_REGISTRY: dict[str, ThemeConfig] = {
    "historic":       HistoricTheme(),
    "parchment_light": ParchmentLightTheme(),
    "dark_scroll":    DarkScrollTheme(),
}


def get_theme(theme_id: str) -> ThemeConfig:
    """Retrieve a theme by ID, falling back to 'historic'."""
    return THEME_REGISTRY.get(theme_id, HistoricTheme())


# ---------------------------------------------------------------------------
# CSS Generator
# ---------------------------------------------------------------------------

class ThemeEngine:
    """
    Converts a ThemeConfig into a complete CSS stylesheet string.

    The generated CSS targets the HTML structure produced by html_builder.py.
    """

    def __init__(self, config: ThemeConfig) -> None:
        self.config = config

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def get_full_css(self, inline_fonts: bool = True) -> str:
        """
        Return the complete CSS string.

        Args:
            inline_fonts: If True, attempt to embed fonts as base64 data URIs.
                          Falls back to @import from Google Fonts.
        """
        parts: list[str] = []

        # 1. Reset / base
        parts.append(self._reset_css())

        # 2. Font declarations
        parts.append(self._font_declarations(inline_fonts))

        # 3. Page / print rules
        parts.append(self._print_css())

        # 4. Root layout
        parts.append(self._layout_css())

        # 5. Typography
        parts.append(self._typography_css())

        # 6. Component styles
        parts.append(self._component_css())

        # 7. Decorative / ornamental
        parts.append(self._decorative_css())

        # 8. Theme-specific extras
        if self.config.extra_css:
            parts.append(f"/* Theme extras */\n{self.config.extra_css}")

        return "\n\n".join(filter(None, parts))

    # ------------------------------------------------------------------
    # CSS section generators
    # ------------------------------------------------------------------

    def _reset_css(self) -> str:
        return textwrap.dedent("""\
            /* === RESET === */
            *, *::before, *::after {
                box-sizing: border-box;
                margin: 0;
                padding: 0;
            }
            html {
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }
        """)

    def _font_declarations(self, inline_fonts: bool) -> str:
        c = self.config
        lines: list[str] = ["/* === FONTS === */"]

        # Try local fonts first
        local_declarations = self._build_local_font_declarations()
        if local_declarations:
            lines.append(local_declarations)
        elif c.google_fonts_url:
            lines.append(f"@import url('{c.google_fonts_url}');")

        return "\n".join(lines)

    def _build_local_font_declarations(self) -> str:
        """Build @font-face blocks for fonts found in assets/fonts/."""
        if not _FONTS_DIR.exists():
            return ""

        blocks: list[str] = []
        ext_format = {
            ".woff2": "woff2",
            ".woff":  "woff",
            ".ttf":   "truetype",
            ".otf":   "opentype",
        }

        for family, filename in self.config.local_fonts.items():
            font_path = _FONTS_DIR / filename
            if not font_path.exists():
                continue
            suffix = font_path.suffix.lower()
            fmt = ext_format.get(suffix, "truetype")
            try:
                data = font_path.read_bytes()
                b64  = base64.b64encode(data).decode()
                mime = "font/woff2" if fmt == "woff2" else "font/truetype"
                blocks.append(
                    f"@font-face {{\n"
                    f"  font-family: '{family}';\n"
                    f"  src: url('data:{mime};base64,{b64}') format('{fmt}');\n"
                    f"  font-display: swap;\n"
                    f"}}"
                )
            except OSError:
                continue  # Skip unreadable fonts silently

        return "\n".join(blocks)

    def _print_css(self) -> str:
        c = self.config
        orphans = c.orphans
        widows  = c.widows
        avoid   = "avoid" if c.avoid_break_inside_para else "auto"

        return textwrap.dedent(f"""\
            /* === PRINT === */
            @page {{
                margin: {c.page_padding};
                size: A4;
            }}
            @media print {{
                body {{
                    background: {c.bg_color} !important;
                    color: {c.text_color} !important;
                }}
                .manuscript-outer-border {{
                    border: none !important;
                    box-shadow: none !important;
                }}
                p {{
                    orphans: {orphans};
                    widows: {widows};
                    page-break-inside: {avoid};
                }}
                .separator-block {{
                    page-break-inside: avoid;
                }}
            }}
        """)

    def _layout_css(self) -> str:
        c = self.config
        bg_css = self._parchment_bg_css()
        return textwrap.dedent(f"""\
            /* === LAYOUT === */
            body {{
                background-color: {c.bg_color};
                {bg_css}
                color: {c.text_color};
                font-family: {c.body_font_family};
                font-size: {c.body_font_size};
                line-height: {c.line_height};
                letter-spacing: {c.letter_spacing};
                word-spacing: {c.word_spacing};
                min-height: 100vh;
            }}

            .manuscript-root {{
                max-width: {c.content_max_width};
                margin: 40px auto;
                padding: 0;
            }}

            .manuscript-outer-border {{
                border: {c.outer_border_width} {c.border_style} {c.border_color};
                border-radius: {c.border_radius};
                padding: {c.outer_padding};
                background: inherit;
                box-shadow:
                    inset 0 0 20px rgba(0,0,0,0.12),
                    0 4px 24px rgba(0,0,0,0.25);
            }}

            .manuscript-inner-border {{
                border: {c.inner_border_width} {c.inner_border_style} {c.border_inner_color};
                padding: {c.inner_padding};
            }}

            .manuscript-content {{
                padding: 24px 28px;
            }}
        """)

    def _parchment_bg_css(self) -> str:
        c = self.config
        if not c.parchment_texture or not c.texture_file:
            return ""

        texture_path = _TEXTURES_DIR / c.texture_file
        if texture_path.exists():
            try:
                data = texture_path.read_bytes()
                b64  = base64.b64encode(data).decode()
                suffix = texture_path.suffix.lstrip(".").lower()
                mime_map = {"png": "image/png", "jpg": "image/jpeg",
                            "jpeg": "image/jpeg", "webp": "image/webp"}
                mime = mime_map.get(suffix, "image/png")
                return (
                    f"background-image: url('data:{mime};base64,{b64}');\n"
                    f"background-repeat: repeat;\n"
                    f"background-size: auto;\n"
                )
            except OSError:
                pass

        # Fallback: CSS gradient to simulate parchment
        return textwrap.dedent(f"""\
            background-image:
                url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='noise'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.65' numOctaves='3' stitchTiles='stitch'/%3E%3CfeColorMatrix type='saturate' values='0'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23noise)' opacity='{c.texture_opacity}'/%3E%3C/svg%3E");
            background-repeat: repeat;
        """)

    def _typography_css(self) -> str:
        c = self.config
        return textwrap.dedent(f"""\
            /* === TYPOGRAPHY — Scriptorium Style === */

            /* ── Google Fonts load (online fallback) ── */
            @import url('https://fonts.googleapis.com/css2?family=IM+Fell+English:ital@0;1&family=IM+Fell+English+SC&family=UnifrakturMaguntia&display=swap');

            /* ── Title block ── */
            .manuscript-title-block {{
                text-align: center;
                margin-bottom: 1.8em;
                padding-bottom: 0.6em;
            }}

            .manuscript-title {{
                font-family: 'UnifrakturMaguntia', 'IM Fell English', Georgia, serif;
                font-size: {c.title_font_size};
                color: {c.title_color};
                text-align: center;
                line-height: 1.2;
                margin-bottom: 0.25em;
                font-weight: normal;
                letter-spacing: 0.08em;
                /* Scriptorium gold shadow */
                text-shadow: 1px 1px 0px rgba(0,0,0,0.3);
            }}

            .manuscript-subtitle {{
                font-family: 'IM Fell English', 'IM Fell English SC', Georgia, serif;
                font-size: {c.subtitle_font_size};
                color: {c.subtitle_color};
                text-align: center;
                margin: 0.6em 0 1.2em;
                font-weight: normal;
                font-style: italic;
                letter-spacing: 0.04em;
            }}

            /* ── Body paragraphs — THE KEY SCRIPTORIUM STYLE ──
               Every word rendered in IM Fell English SC (small-caps),
               justified, wide letter-spacing, aged parchment feel.      */
            .manuscript-paragraph {{
                font-family: 'IM Fell English SC', 'IM Fell English', Georgia, serif;
                font-size: {c.body_font_size};
                font-variant: small-caps;
                font-variant-numeric: oldstyle-nums;
                text-align: justify;
                text-indent: {c.paragraph_indent};
                margin: 0 0 1em 0;
                line-height: {c.line_height};
                letter-spacing: 0.06em;
                word-spacing: 0.08em;
                color: {c.text_color};
                hyphens: auto;
                -webkit-hyphens: auto;
                overflow: hidden;
            }}

            /* ── Drop cap paragraph ── */
            .dropcap-para {{
                text-indent: 0;
                overflow: visible;
            }}

            /* ── Drop cap letter — large crimson initial ── */
            .dropcap {{
                float: {c.dropcap_float};
                font-family: 'UnifrakturMaguntia', 'IM Fell English', Georgia, serif;
                font-size: {c.dropcap_font_size};
                line-height: {c.dropcap_line_height};
                color: {c.dropcap_color};
                margin: {c.dropcap_margin};
                padding: {c.dropcap_padding};
                display: block;
                shape-outside: margin-box;
                font-weight: normal;
                font-variant: normal;
                /* Matches Scriptorium crimson initial */
                text-shadow: 1px 2px 3px rgba(0,0,0,0.2);
            }}

            /* ── First line of EVERY paragraph in full caps + spaced ──
               This is the signature Scriptorium look:
               "UPON A DAY  THE KING SUMMONED..."               */
            .manuscript-paragraph::first-line {{
                font-variant: small-caps;
                letter-spacing: 0.18em;
                word-spacing: 0.15em;
                font-size: 1.0em;
            }}

            /* ── Ornate words (important highlighted terms) ── */
            .ornate-word {{
                font-family: 'IM Fell English', Georgia, serif;
                font-variant: small-caps;
                color: {c.ornate_color};
                font-size: {c.ornate_font_size};
                letter-spacing: 0.1em;
                font-style: italic;
            }}

            /* ── Emphasis ── */
            .manuscript-emphasis {{
                font-family: 'IM Fell English', Georgia, serif;
                font-style: italic;
                font-variant: normal;
                color: {c.emphasis_color};
            }}

            /* ── Verse / poetry blocks ── */
            .verse-line {{
                display: block;
                font-family: 'IM Fell English', Georgia, serif;
                font-style: italic;
                font-variant: normal;
                color: {c.verse_color};
                line-height: 1.8;
                letter-spacing: 0.04em;
            }}

            .verse-block {{
                border-left: 3px solid {c.border_inner_color};
                padding-left: 1.6em;
                margin: 1.4em 2.5em;
                font-style: italic;
            }}

            /* ── Seal / sigil block ── */
            .seal-text {{
                display: block;
                font-family: 'IM Fell English', Georgia, serif;
                font-variant: small-caps;
                text-align: center;
                color: {c.seal_color};
                font-size: 0.95em;
                font-style: italic;
                letter-spacing: 0.08em;
                margin: 1em 0;
            }}
        """)

    def _component_css(self) -> str:
        c = self.config
        return textwrap.dedent(f"""\
            /* === COMPONENTS === */
            .title-rule {{
                text-align: center;
                color: {c.separator_color};
                font-size: {c.separator_font_size};
                margin: 0.3em 0 0.8em;
                letter-spacing: 0.5em;
            }}

            .separator-block {{
                text-align: center;
                margin: {c.separator_margin};
                color: {c.separator_color};
                font-size: {c.separator_font_size};
                letter-spacing: 0.5em;
                line-height: 1;
            }}

            .separator-symbol {{
                display: inline-block;
                padding: 0 0.8em;
            }}

            /* seal-block layout (colours/font set in typography + extra_css) */
            .seal-block {{
                text-align: center;
                margin: 1.4em 0;
                padding: 0.6em 1em;
                display: block;
                width: 100%;
            }}
        """)


    def _decorative_css(self) -> str:
        c = self.config
        return textwrap.dedent(f"""\
            /* === DECORATIVE === */

            /* Corner ornaments on the outer border via pseudo-elements */
            .manuscript-outer-border {{
                position: relative;
            }}
            .manuscript-outer-border::before,
            .manuscript-outer-border::after {{
                content: "✦";
                position: absolute;
                color: {c.border_color};
                font-size: 1.4em;
                line-height: 1;
            }}
            .manuscript-outer-border::before {{
                top: 6px;
                left: 10px;
            }}
            .manuscript-outer-border::after {{
                top: 6px;
                right: 10px;
            }}

            /* Clearfix for drop caps — ensures container expands around the float */
            .dropcap-para::after {{
                content: "";
                display: table;
                clear: both;
            }}

            /* Every paragraph that follows a dropcap-para clears the float */
            .dropcap-para + .manuscript-paragraph {{
                clear: both;
            }}

            /* Subtle text-shadow for aged look */
            .manuscript-title {{
                text-shadow: 1px 1px 2px rgba(0,0,0,0.15);
            }}

            /* Paragraph first-line small-caps (non-drop-cap paragraphs) */
            .manuscript-paragraph:not(.dropcap-para)::first-line {{
                font-variant: small-caps;
                letter-spacing: 0.08em;
            }}

            /* Link styling */
            a {{
                color: {c.link_color};
                text-decoration: underline;
            }}
        """)