"""
renderer/pdf_generator.py
--------------------------
Converts styled HTML into a PDF file.

Backend priority (all fully offline):
  1. WeasyPrint  — best CSS support, recommended
  2. pdfkit      — fallback; requires wkhtmltopdf binary on $PATH
  3. ReportLab   — pure-Python fallback; simplified rendering

Auto-detects which backends are available and selects the best one.
"""

from __future__ import annotations

import io
import logging
import shutil
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional, Union

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Backend enum + availability detection
# ---------------------------------------------------------------------------

class PDFBackend(Enum):
    WEASYPRINT = "weasyprint"
    REPORTLAB  = "reportlab"
    PDFKIT     = "pdfkit"
    AUTO       = "auto"


def detect_available_backends() -> list[PDFBackend]:
    """Return backends available in the current environment, in priority order."""
    available: list[PDFBackend] = []

    try:
        import weasyprint  # noqa: F401
        available.append(PDFBackend.WEASYPRINT)
    except ImportError:
        pass

    try:
        import pdfkit  # noqa: F401
        if shutil.which("wkhtmltopdf"):
            available.append(PDFBackend.PDFKIT)
    except ImportError:
        pass

    try:
        from reportlab.platypus import SimpleDocTemplate  # noqa: F401
        available.append(PDFBackend.REPORTLAB)
    except ImportError:
        pass

    return available


# ---------------------------------------------------------------------------
# PDF options dataclass
# ---------------------------------------------------------------------------

@dataclass
class PDFOptions:
    """Rendering options forwarded to the PDF backend."""
    page_size:     str   = "A4"
    margin_top:    str   = "15mm"
    margin_bottom: str   = "15mm"
    margin_left:   str   = "18mm"
    margin_right:  str   = "18mm"
    dpi:           int   = 150
    encoding:      str   = "UTF-8"
    zoom:          float = 1.0
    enable_js:     bool  = False
    title:         str   = "Manuscript"
    author:        str   = "Historic PDF Generator"
    subject:       str   = "AI-Generated Historic Manuscript"


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class BasePDFGenerator:
    def __init__(self, options: Optional[PDFOptions] = None) -> None:
        self.options = options or PDFOptions()

    def render_bytes(self, html: str) -> bytes:
        raise NotImplementedError

    def render_file(self, html: str, output_path: Union[str, Path]) -> Path:
        data = self.render_bytes(html)
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
        logger.info("PDF written → %s (%d bytes)", output_path, len(data))
        return output_path


# ---------------------------------------------------------------------------
# WeasyPrint backend
# ---------------------------------------------------------------------------

class WeasyprintGenerator(BasePDFGenerator):
    def render_bytes(self, html: str) -> bytes:
        import weasyprint  # deferred import — keeps module importable if not installed

        wp_logger = logging.getLogger("weasyprint")
        original_level = wp_logger.level
        wp_logger.setLevel(logging.ERROR)
        try:
            return weasyprint.HTML(string=html).write_pdf()
        finally:
            wp_logger.setLevel(original_level)


# ---------------------------------------------------------------------------
# pdfkit backend
# ---------------------------------------------------------------------------

class PdfkitGenerator(BasePDFGenerator):
    def render_bytes(self, html: str) -> bytes:
        import pdfkit  # deferred import

        opts = self.options
        pdfkit_options: dict = {
            "page-size":               opts.page_size,
            "margin-top":              opts.margin_top,
            "margin-bottom":           opts.margin_bottom,
            "margin-left":             opts.margin_left,
            "margin-right":            opts.margin_right,
            "dpi":                     str(opts.dpi),
            "encoding":                opts.encoding,
            "zoom":                    str(opts.zoom),
            "quiet":                   "",
            "disable-smart-shrinking": "",
            "print-media-type":        "",
        }
        if not opts.enable_js:
            pdfkit_options["disable-javascript"] = ""

        result = pdfkit.from_string(html, False, options=pdfkit_options)
        if isinstance(result, bytes):
            return result
        raise RuntimeError("pdfkit did not return PDF bytes.")


# ---------------------------------------------------------------------------
# ReportLab backend (pure-Python fallback)
# ---------------------------------------------------------------------------

class ReportlabGenerator(BasePDFGenerator):
    PARCHMENT_BG = (0.961, 0.902, 0.784)
    DARK_BROWN   = (0.173, 0.102, 0.055)
    CRIMSON      = (0.545, 0.000, 0.000)
    BORDER_BROWN = (0.545, 0.369, 0.235)

    def render_bytes(self, html: str) -> bytes:
        from reportlab.lib.pagesizes import A4, LETTER
        from reportlab.lib.units import mm
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, HRFlowable
        from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER

        opts = self.options
        page_size = A4 if opts.page_size.upper() == "A4" else LETTER
        buf = io.BytesIO()

        def _mm(s: str) -> float:
            return float(s.rstrip("mm").strip() or "15")

        doc = SimpleDocTemplate(
            buf,
            pagesize     = page_size,
            topMargin    = _mm(opts.margin_top) * mm,
            bottomMargin = _mm(opts.margin_bottom) * mm,
            leftMargin   = _mm(opts.margin_left) * mm,
            rightMargin  = _mm(opts.margin_right) * mm,
            title        = opts.title,
            author       = opts.author,
            subject      = opts.subject,
        )

        bg_color     = colors.Color(*self.PARCHMENT_BG)
        text_color   = colors.Color(*self.DARK_BROWN)
        crimson      = colors.Color(*self.CRIMSON)
        border_color = colors.Color(*self.BORDER_BROWN)

        body_style = ParagraphStyle(
            "Body", fontName="Times-Roman", fontSize=12, leading=18,
            textColor=text_color, alignment=TA_JUSTIFY,
            firstLineIndent=24, spaceAfter=6,
        )
        title_style = ParagraphStyle(
            "Title", fontName="Times-Bold", fontSize=24, leading=30,
            textColor=crimson, alignment=TA_CENTER, spaceAfter=6,
        )

        story = self._html_to_story(html, body_style, title_style, crimson, border_color)

        def draw_bg(canvas, doc):
            canvas.saveState()
            canvas.setFillColor(bg_color)
            canvas.rect(0, 0, page_size[0], page_size[1], fill=1, stroke=0)
            m = 10 * mm
            canvas.setStrokeColor(border_color)
            canvas.setLineWidth(2)
            canvas.rect(m, m, page_size[0] - 2*m, page_size[1] - 2*m, fill=0, stroke=1)
            canvas.restoreState()

        doc.build(story, onFirstPage=draw_bg, onLaterPages=draw_bg)
        return buf.getvalue()

    def _html_to_story(self, html, body_style, title_style, crimson, border_color) -> list:
        import re
        import html as html_module
        from reportlab.platypus import Paragraph, Spacer, HRFlowable
        from reportlab.lib.units import mm

        story: list = []

        title_m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.DOTALL | re.IGNORECASE)
        if title_m:
            text = self._strip_tags(title_m.group(1))
            story.append(Spacer(1, 6*mm))
            story.append(Paragraph(f"✦ {text} ✦", title_style))
            story.append(Spacer(1, 2*mm))
            story.append(HRFlowable(width="80%", thickness=1, color=border_color, spaceAfter=6))

        for m in re.finditer(r"<p[^>]*>(.*?)</p>", html, re.DOTALL | re.IGNORECASE):
            text = re.sub(
                r'<span class="ornate-word">(.*?)</span>',
                r'<font color="#8B0000"><i>\1</i></font>',
                m.group(1),
            )
            text = self._strip_non_rl(text)
            if text.strip():
                story.append(Paragraph(text, body_style))

        if not story:
            plain = self._strip_tags(html)
            for para in re.split(r"\n\n+", plain):
                if para.strip():
                    story.append(Paragraph(para.strip(), body_style))

        return story

    @staticmethod
    def _strip_tags(html: str) -> str:
        import re, html as h
        clean = re.sub(r"<[^>]+>", " ", html)
        return re.sub(r"\s+", " ", h.unescape(clean)).strip()

    @staticmethod
    def _strip_non_rl(text: str) -> str:
        import re
        return re.sub(r"<(?!/?(?:font|i|b|u|br|super|sub))[^>]*>", "", text)


# ---------------------------------------------------------------------------
# Dispatcher / factory
# ---------------------------------------------------------------------------

class PDFGenerator:
    """
    High-level generator: selects best available backend automatically.

    Usage::
        gen = PDFGenerator()
        pdf_bytes = gen.render_bytes(html_string)
    """

    def __init__(
        self,
        backend: PDFBackend = PDFBackend.AUTO,
        options: Optional[PDFOptions] = None,
    ) -> None:
        self.options = options or PDFOptions()
        self._backend = self._resolve_backend(backend)
        self._generator: BasePDFGenerator = self._build_generator()
        logger.info("PDFGenerator using backend: %s", self._backend.value)

    def render_bytes(self, html: str) -> bytes:
        return self._generator.render_bytes(html)

    def render_file(self, html: str, output_path: Union[str, Path]) -> Path:
        return self._generator.render_file(html, output_path)

    @property
    def backend_name(self) -> str:
        return self._backend.value

    def _resolve_backend(self, requested: PDFBackend) -> PDFBackend:
        if requested != PDFBackend.AUTO:
            return requested
        available = detect_available_backends()
        if not available:
            raise RuntimeError(
                "No PDF backend available.\n"
                "Install one of:\n"
                "  pip install weasyprint\n"
                "  pip install pdfkit  (+ wkhtmltopdf)\n"
                "  pip install reportlab"
            )
        return available[0]

    def _build_generator(self) -> BasePDFGenerator:
        mapping = {
            PDFBackend.WEASYPRINT: WeasyprintGenerator,
            PDFBackend.PDFKIT:     PdfkitGenerator,
            PDFBackend.REPORTLAB:  ReportlabGenerator,
        }
        cls = mapping.get(self._backend)
        if cls is None:
            raise ValueError(f"Unknown backend: {self._backend}")
        return cls(options=self.options)


# ---------------------------------------------------------------------------
# Convenience functions
# ---------------------------------------------------------------------------

def html_to_pdf_bytes(
    html: str,
    options: Optional[PDFOptions] = None,
    backend: PDFBackend = PDFBackend.AUTO,
) -> bytes:
    return PDFGenerator(backend=backend, options=options).render_bytes(html)


def html_to_pdf_file(
    html: str,
    output_path: Union[str, Path],
    options: Optional[PDFOptions] = None,
    backend: PDFBackend = PDFBackend.AUTO,
) -> Path:
    return PDFGenerator(backend=backend, options=options).render_file(html, output_path)


def get_available_backends() -> list[str]:
    return [b.value for b in detect_available_backends()]