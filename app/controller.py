"""
app/controller.py

Orchestration layer — the single bridge between the Streamlit UI
and the engine + renderer stacks.

The UI calls ONE method: Controller.run_pipeline(text, theme_id).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from app.config import (
    LLM, PDF, TRANSFORMER, OUTPUT_DIR,
    get_theme, ThemeMeta,
)
from app.utils import (
    sanitise_input, timestamped_filename, write_bytes,
    PipelineProgress, ms_to_human,
    get_system_info, dependency_warnings, st_get,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result Data Model
# ---------------------------------------------------------------------------

@dataclass
class PipelineResult:
    success: bool
    theme_id: str
    html_preview: str = ""
    pdf_bytes: Optional[bytes] = None
    pdf_path: Optional[Path] = None
    transformed_title: str = ""
    word_count: int = 0
    ornate_count: int = 0
    model_used: str = ""
    step_timings: dict = field(default_factory=dict)
    total_ms: float = 0.0
    error: Optional[str] = None
    warnings: list = field(default_factory=list)

    def timing_summary(self) -> str:
        lines = [f"  • {step}: {ms_to_human(ms)}" for step, ms in self.step_timings.items()]
        lines.append(f"  **Total: {ms_to_human(self.total_ms)}**")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------

class Controller:

    def __init__(self):
        self._client = None
        self._sysinfo: Optional[dict] = None
        logger.info("Controller initialised")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run_pipeline(
        self,
        raw_text: str,
        theme_id: str = "historic",
        on_status=None,
    ) -> PipelineResult:

        t0 = time.perf_counter()

        def _status(msg: str):
            logger.info(msg)
            if on_status:
                on_status(msg)

        # Resolve theme
        try:
            theme = get_theme(theme_id)
        except KeyError as exc:
            return PipelineResult(success=False, theme_id=theme_id, error=str(exc))

        # Sanitise input
        clean_text, input_warnings = sanitise_input(
            raw_text, max_chars=TRANSFORMER.max_input_chars
        )
        if not clean_text:
            return PipelineResult(
                success=False,
                theme_id=theme_id,
                error="Input text is empty or too short (minimum 20 characters).",
            )

        progress = PipelineProgress(["AI Transform", "Build HTML", "Render PDF"])
        result = PipelineResult(success=False, theme_id=theme_id, warnings=list(input_warnings))

        # Step 1: AI Transform
        _status("Transforming text with the local AI model...")
        with progress.step("AI Transform") as timer:
            try:
                transform_result = self._run_transform(clean_text, theme)
            except Exception as exc:
                result.error = f"AI transformation failed: {exc}"
                result.total_ms = (time.perf_counter() - t0) * 1000
                return result

        result.step_timings["AI Transform"] = timer.elapsed_ms

        if not transform_result.success:
            result.error = (
                "AI transformation produced no content.\n\n"
                "Make sure Ollama is running and a model is pulled: "
                "`ollama pull mistral`"
            )
            result.total_ms = (time.perf_counter() - t0) * 1000
            return result

        result.transformed_title = transform_result.doc.title or ""
        result.word_count = transform_result.doc.word_count()
        result.model_used = st_get("selected_model") or LLM.default_model
        if transform_result.warnings:
            result.warnings.extend(transform_result.warnings)

        # Step 2: Build HTML
        _status("Rendering HTML manuscript...")
        with progress.step("Build HTML") as timer:
            try:
                html_string = self._run_html_builder(transform_result)
            except Exception as exc:
                result.error = f"HTML rendering failed: {exc}"
                result.total_ms = (time.perf_counter() - t0) * 1000
                return result

        result.step_timings["Build HTML"] = timer.elapsed_ms
        result.html_preview = html_string

        # Step 3: PDF Generation
        _status("Generating PDF...")
        with progress.step("Render PDF") as timer:
            pdf_bytes, pdf_error = self._run_pdf_generator(html_string)

        result.step_timings["Render PDF"] = timer.elapsed_ms

        if pdf_error:
            result.warnings.append(f"PDF generation warning: {pdf_error}")
        if pdf_bytes:
            pdf_path = self._save_pdf(pdf_bytes, result.transformed_title or "manuscript")
            result.pdf_bytes = pdf_bytes
            result.pdf_path = pdf_path

        result.total_ms = (time.perf_counter() - t0) * 1000
        result.success = True
        _status(f"Complete in {ms_to_human(result.total_ms)}")
        return result

    # ------------------------------------------------------------------
    # Health & Diagnostics
    # ------------------------------------------------------------------

    def check_ollama_health(self) -> tuple:
        try:
            client = self._get_client()
            client.health_check()
            models = client.list_models()
            if models:
                return True, f"Running  •  {len(models)} model(s): {', '.join(models[:3])}"
            return False, "Ollama running but no models found. Run: `ollama pull mistral`"
        except Exception as exc:
            return False, f"Error checking Ollama: {exc}"

    def get_available_models(self) -> list:
        try:
            return self._get_client().list_models()
        except Exception:
            return []

    def system_info(self) -> dict:
        if self._sysinfo is None:
            self._sysinfo = get_system_info()
        return self._sysinfo

    def system_warnings(self) -> list:
        return dependency_warnings(self.system_info())

    # ------------------------------------------------------------------
    # Private: OllamaClient singleton
    # ------------------------------------------------------------------

    def _get_client(self):
        if self._client is None:
            from engine.ollama_client import OllamaClient, OllamaConfig
            cfg = OllamaConfig()
            cfg.base_url       = f"{LLM.host}:{LLM.port}"
            cfg.model          = LLM.default_model
            cfg.timeout        = LLM.timeout_seconds
            cfg.temperature    = LLM.temperature
            cfg.top_p          = LLM.top_p
            cfg.repeat_penalty = LLM.repeat_penalty
            cfg.max_retries    = LLM.max_retries
            self._client = OllamaClient(cfg)
        return self._client

    # ------------------------------------------------------------------
    # Private: Pipeline steps
    # ------------------------------------------------------------------

    def _run_transform(self, text: str, theme: ThemeMeta):
        """Run TextTransformer. Returns TransformResult with .doc and .raw_llm."""
        from engine.text_transformer import TextTransformer, TransformerConfig
        from engine.prompt_builder import Theme

        cfg = TransformerConfig(
            ollama_base_url = f"{LLM.host}:{LLM.port}",
            model           = st_get("selected_model") or LLM.default_model,
            temperature     = LLM.temperature,
            timeout         = LLM.timeout_seconds,
            max_retries     = LLM.max_retries,
            default_theme   = Theme(theme.id),
            max_input_words = TRANSFORMER.max_input_chars // 6,
        )
        transformer = TextTransformer(config=cfg, client=self._get_client())
        return transformer.transform(text, theme=Theme(theme.id))

    def _run_html_builder(self, transform_result) -> str:
        """
        Build HTML from TransformResult.

        HTMLBuilder constructor: HTMLBuilder(theme=ThemeConfig, title=str)
        HTMLBuilder.build(raw_tagged_string) -> complete HTML string
        """
        from renderer.html_builder import HTMLBuilder
        from renderer.theme_engine import HistoricTheme

        raw_llm = transform_result.raw_llm or ""
        title   = transform_result.doc.title or "Manuscript"

        builder = HTMLBuilder(theme=HistoricTheme(), title=title)
        return builder.build(raw_llm)

    def _run_pdf_generator(self, html: str) -> tuple:
        """Render HTML to PDF bytes. Returns (bytes, None) or (None, error_str)."""
        from renderer.pdf_generator import PDFGenerator, PDFOptions

        options = PDFOptions(
            page_size     = PDF.page_size,
            margin_top    = f"{PDF.margin_top_mm}mm",
            margin_bottom = f"{PDF.margin_bottom_mm}mm",
            margin_left   = f"{PDF.margin_left_mm}mm",
            margin_right  = f"{PDF.margin_right_mm}mm",
        )
        try:
            return PDFGenerator(options=options).render_bytes(html), None
        except Exception as exc:
            logger.error("PDF generation failed: %s", exc)
            return None, str(exc)

    def _save_pdf(self, data: bytes, title: str) -> Path:
        filename = timestamped_filename(prefix="manuscript", ext=".pdf")
        path = OUTPUT_DIR / filename
        write_bytes(path, data)
        logger.info("PDF saved: %s (%d bytes)", path, len(data))
        return path