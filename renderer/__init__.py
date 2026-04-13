"""
renderer/__init__.py
--------------------
Public API surface for the renderer package.

Typical usage from app/controller.py::

    from renderer import render_pipeline, RenderResult

    result = render_pipeline(
        tagged_text="<title>My Scroll</title><dropcap>T</dropcap>he quick...",
        title="My Historic Document",
        theme_id="historic",
        pdf_options=None,
    )
    pdf_bytes   = result.pdf_bytes
    html_string = result.html

Or lower-level::

    from renderer import HTMLBuilder, PDFGenerator, HistoricTheme
"""

from renderer.theme_engine import (
    ThemeConfig,
    ThemeEngine,
    HistoricTheme,
    ParchmentLightTheme,
    DarkScrollTheme,
    THEME_REGISTRY,
    get_theme,
)

from renderer.html_builder import (
    HTMLBuilder,
    DocumentNode,
    NodeType,
    parse_tagged_text,
    build_html,
    build_preview_snippet,
    sanitise_llm_output,
)

from renderer.pdf_generator import (
    PDFGenerator,
    PDFOptions,
    PDFBackend,
    html_to_pdf_bytes,
    html_to_pdf_file,
    get_available_backends,
)

from dataclasses import dataclass, field
from typing import Optional


# ---------------------------------------------------------------------------
# High-level pipeline result
# ---------------------------------------------------------------------------

@dataclass
class RenderResult:
    """Holds every artefact produced by render_pipeline()."""
    html:       str
    pdf_bytes:  bytes
    theme_id:   str
    backend:    str
    node_count: int
    warnings:   list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Integrated pipeline
# ---------------------------------------------------------------------------

def render_pipeline(
    tagged_text: str,
    title: str = "Manuscript",
    theme_id: str = "historic",
    pdf_options: Optional[PDFOptions] = None,
    pdf_backend: PDFBackend = PDFBackend.AUTO,
) -> RenderResult:
    """
    Full pipeline: tagged text → HTML → PDF.

    Args:
        tagged_text: String with <ornate>, <dropcap>, <title> etc. tags.
        title:       Document title.
        theme_id:    One of the keys in THEME_REGISTRY.
        pdf_options: Override PDF rendering options.
        pdf_backend: Force a specific PDF backend.

    Returns:
        RenderResult with .html and .pdf_bytes populated.
    """
    import logging
    log = logging.getLogger(__name__)

    warnings: list[str] = []

    # 1. Select theme
    theme = get_theme(theme_id)

    # 2. Build HTML
    builder = HTMLBuilder(theme=theme, title=title)
    nodes   = parse_tagged_text(tagged_text)
    html    = builder.build_from_nodes(nodes)

    log.debug("HTML built: %d nodes, %d chars", len(nodes), len(html))

    # 3. Generate PDF
    opts = pdf_options or PDFOptions(title=title)
    try:
        gen       = PDFGenerator(backend=pdf_backend, options=opts)
        pdf_bytes = gen.render_bytes(html)
        backend   = gen.backend_name
    except Exception as exc:
        log.warning("Primary PDF backend failed (%s); falling back.", exc)
        warnings.append(f"PDF backend warning: {exc}")
        # Last-resort fallback to ReportLab
        gen       = PDFGenerator(backend=PDFBackend.REPORTLAB, options=opts)
        pdf_bytes = gen.render_bytes(html)
        backend   = gen.backend_name

    return RenderResult(
        html       = html,
        pdf_bytes  = pdf_bytes,
        theme_id   = theme_id,
        backend    = backend,
        node_count = len(nodes),
        warnings   = warnings,
    )


__all__ = [
    # Theme
    "ThemeConfig",
    "ThemeEngine",
    "HistoricTheme",
    "ParchmentLightTheme",
    "DarkScrollTheme",
    "THEME_REGISTRY",
    "get_theme",
    # HTML
    "HTMLBuilder",
    "DocumentNode",
    "NodeType",
    "parse_tagged_text",
    "build_html",
    "build_preview_snippet",
    # PDF
    "PDFGenerator",
    "PDFOptions",
    "PDFBackend",
    "html_to_pdf_bytes",
    "html_to_pdf_file",
    "get_available_backends",
    # Pipeline
    "RenderResult",
    "render_pipeline",
]