"""
app/config.py

Central configuration for the Themed PDF Generator application.
All paths, theme metadata, model settings, and UI constants live here.
Importing this module is the single source of truth for the whole stack.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Directory Layout
# ---------------------------------------------------------------------------

ROOT_DIR        = Path(__file__).parent.parent.resolve()
APP_DIR         = ROOT_DIR / "app"
ENGINE_DIR      = ROOT_DIR / "engine"
RENDERER_DIR    = ROOT_DIR / "renderer"
ASSETS_DIR      = RENDERER_DIR / "assets"
FONTS_DIR       = ASSETS_DIR / "fonts"
OUTPUT_DIR      = ROOT_DIR / "output"
TEMP_DIR        = ROOT_DIR / ".tmp"

# Ensure runtime directories exist
for _d in (OUTPUT_DIR, TEMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Ollama / LLM Settings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LLMConfig:
    host: str               = "http://localhost"
    port: int               = 11434
    default_model: str      = "mistral"
    fallback_models: tuple  = ("llama3", "llama2", "phi3")
    timeout_seconds: int    = 120
    temperature: float      = 0.72
    top_p: float            = 0.90
    repeat_penalty: float   = 1.10
    num_ctx: int            = 4096
    keep_alive: str         = "5m"
    max_retries: int        = 3

LLM = LLMConfig(
    host=os.getenv("OLLAMA_HOST", "http://localhost"),
    port=int(os.getenv("OLLAMA_PORT", "11434")),
    default_model=os.getenv("OLLAMA_MODEL", "mistral"),
)


# ---------------------------------------------------------------------------
# Theme Registry
# ---------------------------------------------------------------------------

@dataclass
class ThemeMeta:
    """Metadata about a visual/AI theme available in the UI."""
    id: str
    label: str
    description: str
    icon: str
    css_class: str
    ai_style_hint: str                        # Short phrase fed to LLM
    background_texture: str                   # filename under assets/
    primary_font: str
    display_font: str
    accent_color: str
    separator_glyph: str
    enabled: bool = True
    coming_soon: bool = False
    extra_css_vars: dict[str, str] = field(default_factory=dict)


THEMES: dict[str, ThemeMeta] = {
    "historic": ThemeMeta(
        id="historic",
        label="⚔  Historic Manuscript",
        description=(
            "Transform your text into an illuminated medieval manuscript — "
            "parchment texture, drop caps, ornate vocabulary, and ancient flourishes."
        ),
        icon="⚔",
        css_class="theme-historic",
        ai_style_hint="medieval illuminated manuscript with archaic vocabulary",
        background_texture="parchment.png",
        primary_font="IM Fell English",
        display_font="MedievalSharp",
        accent_color="#8B1A1A",
        separator_glyph="⚔ ✦ ⚔",
        enabled=True,
        extra_css_vars={
            "--drop-cap-size": "5.5rem",
            "--ornate-color": "#6B3A2A",
            "--border-style": "double",
        },
    ),
    "gothic": ThemeMeta(
        id="gothic",
        label="🦇  Gothic Grimoire",
        description="Dark grimoire aesthetic. Coming soon.",
        icon="🦇",
        css_class="theme-gothic",
        ai_style_hint="gothic grimoire",
        background_texture="dark_vellum.png",
        primary_font="UnifrakturMaguntia",
        display_font="UnifrakturMaguntia",
        accent_color="#4A0E0E",
        separator_glyph="✸ ✸ ✸",
        enabled=False,
        coming_soon=True,
    ),
    "renaissance": ThemeMeta(
        id="renaissance",
        label="🎨  Renaissance Scroll",
        description="Florentine renaissance lettering. Coming soon.",
        icon="🎨",
        css_class="theme-renaissance",
        ai_style_hint="renaissance humanist scroll",
        background_texture="cream_scroll.png",
        primary_font="Cinzel",
        display_font="Cinzel Decorative",
        accent_color="#2C4A1E",
        separator_glyph="✦ ✦ ✦",
        enabled=False,
        coming_soon=True,
    ),
}

DEFAULT_THEME = "historic"

def get_theme(theme_id: str) -> ThemeMeta:
    if theme_id not in THEMES:
        raise KeyError(f"Unknown theme: {theme_id!r}. Available: {list(THEMES)}")
    return THEMES[theme_id]

def enabled_themes() -> list[ThemeMeta]:
    return [t for t in THEMES.values() if t.enabled]


# ---------------------------------------------------------------------------
# PDF Settings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PDFConfig:
    page_size: str          = "A4"
    margin_top_mm: int      = 25
    margin_bottom_mm: int   = 25
    margin_left_mm: int     = 30
    margin_right_mm: int    = 30
    dpi: int                = 150
    output_prefix: str      = "manuscript"
    embed_fonts: bool       = True
    prefer_weasyprint: bool = True    # fall back to pdfkit if not installed

PDF = PDFConfig()


# ---------------------------------------------------------------------------
# Transformer Settings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TransformerConfig:
    max_input_chars: int    = 8_000
    min_input_chars: int    = 20
    quality_check: bool     = True
    max_refine_retries: int = 2
    min_ornate_tags: int    = 2

TRANSFORMER = TransformerConfig()


# ---------------------------------------------------------------------------
# UI / Streamlit Settings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UIConfig:
    page_title: str         = "SCRIPTORIUM — Themed PDF Generator"
    page_icon: str          = "⚔"
    layout: str             = "wide"
    sidebar_state: str      = "expanded"
    preview_height_px: int  = 640
    max_preview_chars: int  = 12_000
    show_debug_panel: bool  = bool(os.getenv("DEBUG_PANEL", ""))
    show_timing: bool       = True
    toast_duration_ms: int  = 3000

UI = UIConfig()


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT: str = "%(asctime)s [%(levelname)s] %(name)s — %(message)s"


# ---------------------------------------------------------------------------
# Utility: dump all config as dict (for debug panel)
# ---------------------------------------------------------------------------

def all_config_as_dict() -> dict[str, Any]:
    return {
        "llm": LLM.__dict__,
        "pdf": PDF.__dict__,
        "transformer": TRANSFORMER.__dict__,
        "ui": UI.__dict__,
        "paths": {
            "root": str(ROOT_DIR),
            "assets": str(ASSETS_DIR),
            "output": str(OUTPUT_DIR),
            "temp": str(TEMP_DIR),
        },
        "themes": {k: v.label for k, v in THEMES.items()},
    }