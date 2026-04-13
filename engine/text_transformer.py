"""
engine/text_transformer.py
--------------------------
Main AI transformation pipeline.

Flow
----
  raw text
      │
      ▼
  PromptBuilder  →  PromptPackage (system + user prompt)
      │
      ▼
  OllamaClient   →  raw LLM response (XML string)
      │
      ▼
  ManuscriptXMLParser  →  ManuscriptDoc (structured DOM)
      │
      ▼
  DecorationPipeline   →  decorated ManuscriptDoc
      │
      ▼
  TransformResult  (returned to controller / UI)

Design
------
* All state is immutable across pipeline stages (new objects, not mutation).
* XML parsing is fault-tolerant: falls back gracefully if the LLM produces
  slightly malformed output.
* Every stage is independently testable.
"""

from __future__ import annotations

import logging
import re
import textwrap
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Optional

from engine.decorators import (
    DecorationPipeline,
    ManuscriptDoc,
    Paragraph,
    Section,
    SeparatorStyle,
    render_plain_text,
)
from engine.ollama_client import (
    CompletionResponse,
    OllamaClient,
    OllamaConfig,
    OllamaConnectionError,
    OllamaGenerationError,
    OllamaModelNotFoundError,
    get_client,
)
from engine.prompt_builder import (
    PromptBuilder,
    PromptBuilderConfig,
    Theme,
    ToneHint,
    estimate_output_tokens,
    truncate_for_context,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass
class TransformerConfig:
    """Unified configuration for the TextTransformer pipeline."""

    # LLM settings
    ollama_base_url: str = "http://localhost:11434"
    model: str = "mistral"
    temperature: float = 0.72
    max_output_tokens: int = 2048
    timeout: int = 120
    max_retries: int = 3

    # Prompt settings
    default_theme: Theme = Theme.HISTORIC
    default_tone: ToneHint = ToneHint.AUTO
    max_input_words: int = 1200           # truncate input beyond this

    # Decoration settings
    separator_style: SeparatorStyle = SeparatorStyle.SWORDS
    flanking_ornaments: bool = True

    # Behaviour
    validate_xml: bool = True             # attempt XML parsing; fallback on failure
    preserve_raw: bool = True             # store raw LLM output in result


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class TransformResult:
    """
    Complete output of a single transformation run.

    Attributes
    ----------
    doc          : Parsed and decorated ManuscriptDoc.
    plain_text   : Plain-text rendering of the manuscript (for previews).
    raw_llm      : The raw XML string returned by the LLM.
    prompt_tokens: LLM input token count.
    output_tokens: LLM output token count.
    duration_s   : Wall-clock time for the entire pipeline.
    theme        : Theme used.
    tone         : Tone used.
    warnings     : Non-fatal issues encountered during parsing.
    was_truncated: Whether the input was truncated before sending to the LLM.
    """

    doc: ManuscriptDoc
    plain_text: str
    raw_llm: str
    prompt_tokens: int
    output_tokens: int
    duration_s: float
    theme: str
    tone: str
    warnings: list[str] = field(default_factory=list)
    was_truncated: bool = False

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.output_tokens

    @property
    def success(self) -> bool:
        return self.doc.has_content

    def summary(self) -> str:
        status = "✓ OK" if self.success else "✗ EMPTY"
        trunc = " [INPUT TRUNCATED]" if self.was_truncated else ""
        warns = f"  Warnings: {len(self.warnings)}" if self.warnings else ""
        return (
            f"TransformResult {status}{trunc}\n"
            f"  Theme   : {self.theme}  |  Tone: {self.tone}\n"
            f"  Sections: {len(self.doc.sections)}  |  Words: {self.doc.word_count()}\n"
            f"  Tokens  : {self.prompt_tokens} → {self.output_tokens} (total {self.total_tokens})\n"
            f"  Duration: {self.duration_s:.2f}s{warns}"
        )


# ---------------------------------------------------------------------------
# XML parser
# ---------------------------------------------------------------------------

class ManuscriptXMLParser:
    """
    Parses the LLM's XML output into a ManuscriptDoc.

    The parser is lenient by design — medieval LLMs sometimes produce
    slightly malformed XML.  It tries multiple recovery strategies before
    giving up and building a minimal single-section document from the raw text.
    """

    # Tags we recognise
    TAG_MANUSCRIPT  = "manuscript"
    TAG_TITLE       = "title"
    TAG_SECTION     = "section"
    TAG_PARA        = "para"
    TAG_DROPCAP     = "dropcap"
    TAG_ORNATE      = "ornate"
    TAG_SEPARATOR   = "separator"
    TAG_VERSE       = "verse"
    TAG_MARGINNOTE  = "marginnote"

    def parse(
        self,
        xml_text: str,
        theme: str = "historic",
        tone: str = "auto",
    ) -> tuple[ManuscriptDoc, list[str]]:
        """
        Parse *xml_text* into a ManuscriptDoc.

        Returns (doc, warnings).  warnings is empty on clean parse.
        """
        warnings: list[str] = []
        clean_xml = self._preprocess(xml_text)

        # Attempt 1: direct parse
        root = self._try_parse(clean_xml)

        # Attempt 2: wrap in a root element if needed
        if root is None:
            wrapped = f"<manuscript>{clean_xml}</manuscript>"
            root = self._try_parse(wrapped)
            if root is not None:
                warnings.append("XML had no <manuscript> wrapper; auto-wrapped.")

        # Attempt 3: strip invalid characters and retry
        if root is None:
            sanitised = self._sanitise_xml(clean_xml)
            root = self._try_parse(f"<manuscript>{sanitised}</manuscript>")
            if root is not None:
                warnings.append("XML contained illegal characters; sanitised.")

        # Fallback: build a minimal single-section doc from plain text
        if root is None:
            warnings.append(
                "XML parsing failed entirely; falling back to plain-text extraction."
            )
            return self._fallback_doc(xml_text, theme, tone), warnings

        doc = self._build_doc(root, theme, tone)
        doc.raw_xml = xml_text
        return doc, warnings

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _preprocess(self, text: str) -> str:
        """Strip common LLM preamble before the XML block."""
        # Find the <manuscript> tag; discard anything before it
        start = text.find("<manuscript")
        if start > 0:
            text = text[start:]
        # Strip trailing content after </manuscript>
        end = text.rfind("</manuscript>")
        if end != -1:
            text = text[:end + len("</manuscript>")]
        return text.strip()

    def _try_parse(self, xml_text: str) -> Optional[ET.Element]:
        try:
            return ET.fromstring(xml_text)
        except ET.ParseError:
            return None

    def _sanitise_xml(self, text: str) -> str:
        """Remove characters illegal in XML 1.0."""
        illegal = re.compile(
            r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x84\x86-\x9f"
            r"\ud800-\udfff\ufffe\uffff]"
        )
        return illegal.sub("", text)

    def _build_doc(self, root: ET.Element, theme: str, tone: str) -> ManuscriptDoc:
        doc = ManuscriptDoc(theme=theme, tone=tone)

        # Title
        title_el = root.find(self.TAG_TITLE)
        if title_el is not None:
            doc.title = self._inner_text(title_el).strip()

        # Sections
        section_els = root.findall(self.TAG_SECTION)

        if not section_els:
            # No explicit sections — treat the whole manuscript body as one section
            section_els_fallback = [root]
            for el in section_els_fallback:
                sec = self._parse_section(el, is_root_fallback=True)
                if sec.paragraphs:
                    doc.sections.append(sec)
        else:
            for el in section_els:
                sec = self._parse_section(el)
                if sec.paragraphs or sec.title:
                    doc.sections.append(sec)

        return doc

    def _parse_section(
        self, el: ET.Element, is_root_fallback: bool = False
    ) -> Section:
        sec = Section()

        # Section-level title (optional)
        title_el = el.find(self.TAG_TITLE)
        if title_el is not None:
            sec.title = self._inner_text(title_el).strip()

        # Margin notes
        for mn_el in el.findall(self.TAG_MARGINNOTE):
            sec.margin_notes.append(self._inner_text(mn_el).strip())

        # Paragraphs
        para_els = el.findall(self.TAG_PARA)

        if not para_els and not is_root_fallback:
            # Treat the section's text content as a single paragraph
            raw = self._inner_xml(el).strip()
            if raw:
                sec.paragraphs.append(Paragraph(content=raw))
        elif is_root_fallback:
            # Extract paragraphs from the root element, skipping <title>
            for child in el:
                if child.tag == self.TAG_TITLE:
                    continue
                if child.tag == self.TAG_PARA:
                    sec.paragraphs.append(self._parse_para(child))
                elif child.tag == self.TAG_VERSE:
                    sec.paragraphs.append(
                        Paragraph(content=self._inner_xml(child), is_verse=True)
                    )
                elif child.tag == self.TAG_SECTION:
                    # Nested section — flatten
                    for nested_para in child.findall(self.TAG_PARA):
                        sec.paragraphs.append(self._parse_para(nested_para))
        else:
            for para_el in para_els:
                sec.paragraphs.append(self._parse_para(para_el))

        # Verse blocks at section level
        for verse_el in el.findall(self.TAG_VERSE):
            verse_text = self._inner_xml(verse_el).strip()
            if verse_text:
                sec.paragraphs.append(Paragraph(content=verse_text, is_verse=True))

        return sec

    def _parse_para(self, el: ET.Element) -> Paragraph:
        content = self._inner_xml(el).strip()
        is_verse = el.tag == self.TAG_VERSE
        para = Paragraph(content=content, is_verse=is_verse)

        # Dropcap inline
        dc_el = el.find(self.TAG_DROPCAP)
        if dc_el is not None and dc_el.text:
            para.dropcap_char = dc_el.text.strip()[:1]

        return para

    def _inner_text(self, el: ET.Element) -> str:
        """Extract all text content, ignoring child tags."""
        return (el.text or "") + "".join(
            (child.tail or "") for child in el
        )

    def _inner_xml(self, el: ET.Element) -> str:
        """
        Serialise the inner content of an element as an XML string,
        preserving child tags (e.g., <ornate>, <dropcap>).
        """
        parts = []
        if el.text:
            parts.append(el.text)
        for child in el:
            if child.tag == "separator":
                parts.append("<separator/>")
            else:
                child_xml = ET.tostring(child, encoding="unicode")
                parts.append(child_xml)
            if child.tail:
                parts.append(child.tail)
        return "".join(parts)

    def _fallback_doc(self, raw_text: str, theme: str, tone: str) -> ManuscriptDoc:
        """
        Build a minimal ManuscriptDoc from raw text when XML parsing fails.

        Splits on double-newlines to form paragraphs.
        """
        doc = ManuscriptDoc(theme=theme, tone=tone, raw_xml=raw_text)
        sec = Section()

        # Try to extract a title from the first non-empty line
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
        if lines:
            first = lines[0]
            if len(first) < 100 and not first.endswith("."):
                doc.title = re.sub(r"<[^>]+>", "", first)  # strip any tags
                rest = "\n".join(lines[1:])
            else:
                rest = "\n".join(lines)
        else:
            rest = raw_text

        # Split into paragraphs on blank lines
        paragraphs_raw = re.split(r"\n{2,}", rest)
        for pr in paragraphs_raw:
            cleaned = re.sub(r"<[^>]+>", "", pr).strip()
            if cleaned:
                sec.paragraphs.append(Paragraph(content=cleaned))

        if not sec.paragraphs:
            sec.paragraphs.append(Paragraph(content=rest.strip()))

        doc.sections.append(sec)
        return doc


# ---------------------------------------------------------------------------
# Main transformer
# ---------------------------------------------------------------------------

class TextTransformer:
    """
    Orchestrates the full AI text transformation pipeline.

    Stages
    ------
    1. Input validation & optional truncation
    2. Prompt construction (PromptBuilder)
    3. LLM call (OllamaClient)
    4. XML parsing (ManuscriptXMLParser)
    5. Decoration (DecorationPipeline)
    6. Result packaging (TransformResult)

    Usage
    -----
    >>> transformer = TextTransformer()
    >>> result = transformer.transform(
    ...     raw_text="The meeting was productive.",
    ...     theme=Theme.HISTORIC,
    ...     tone_hint=ToneHint.SCHOLARLY,
    ... )
    >>> print(result.plain_text)
    """

    def __init__(
        self,
        config: Optional[TransformerConfig] = None,
        client: Optional[OllamaClient] = None,
    ) -> None:
        self.config = config or TransformerConfig()
        self._client = client or self._build_client()
        self._prompt_builder = PromptBuilder(
            PromptBuilderConfig(
                default_theme=self.config.default_theme,
                default_tone=self.config.default_tone,
            )
        )
        self._parser = ManuscriptXMLParser()
        self._decoration_pipeline = DecorationPipeline.historic_default(
            separator_style=self.config.separator_style,
            flanking_ornaments=self.config.flanking_ornaments,
        )
        logger.info(
            "TextTransformer ready | model=%s | theme=%s",
            self.config.model,
            self.config.default_theme.value,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def transform(
        self,
        raw_text: str,
        theme: Optional[Theme] = None,
        tone_hint: Optional[ToneHint] = None,
        extra_instructions: Optional[str] = None,
    ) -> TransformResult:
        """
        Run the full transformation pipeline on *raw_text*.

        Parameters
        ----------
        raw_text           : The plain modern text to transform.
        theme              : Target theme (default: config.default_theme).
        tone_hint          : Tonal guidance for the LLM.
        extra_instructions : Additional free-form instructions for the prompt.

        Returns
        -------
        TransformResult with all pipeline outputs.

        Raises
        ------
        OllamaConnectionError   if the Ollama server is unreachable.
        OllamaModelNotFoundError if the model is not available locally.
        ValueError               if raw_text is empty.
        """
        if not raw_text or not raw_text.strip():
            raise ValueError("Input text must not be empty.")

        t_start = time.perf_counter()
        warnings: list[str] = []

        resolved_theme = theme or self.config.default_theme
        resolved_tone = tone_hint or self.config.default_tone

        # Stage 1: truncate if necessary
        processed_text, was_truncated = truncate_for_context(
            raw_text,
            max_input_tokens=self.config.max_input_words,
        )
        if was_truncated:
            warnings.append(
                f"Input was truncated to ~{self.config.max_input_words} words "
                "to fit within the model's context window."
            )
            logger.warning("Input truncated before LLM call.")

        # Stage 2: build prompt
        prompt_pkg = self._prompt_builder.build(
            raw_text=processed_text,
            theme=resolved_theme,
            tone_hint=resolved_tone,
            extra_instructions=extra_instructions,
        )
        logger.info(
            "Prompt built | theme=%s tone=%s est_tokens=%d",
            resolved_theme.value, resolved_tone.value,
            prompt_pkg.estimated_token_count,
        )

        # Stage 3: LLM call
        logger.info("Calling Ollama model '%s'…", self.config.model)
        llm_response: CompletionResponse = self._client.generate(
            prompt=prompt_pkg.user,
            system=prompt_pkg.system,
            model=self.config.model,
            temperature=self.config.temperature,
            max_tokens=self.config.max_output_tokens,
        )
        raw_xml = llm_response.text
        logger.info(
            "LLM responded | tokens: %d → %d | duration: %.1fms",
            llm_response.prompt_tokens,
            llm_response.completion_tokens,
            llm_response.total_duration_ms,
        )

        # Stage 4: parse XML
        doc, parse_warnings = self._parser.parse(
            xml_text=raw_xml,
            theme=resolved_theme.value,
            tone=resolved_tone.value,
        )
        warnings.extend(parse_warnings)
        if parse_warnings:
            logger.warning("Parse warnings: %s", parse_warnings)

        # Stage 5: decorate
        doc = self._decoration_pipeline.run(doc)

        # Stage 6: plain-text rendering
        plain = render_plain_text(doc)

        duration = time.perf_counter() - t_start
        logger.info("Transformation complete in %.2fs", duration)

        return TransformResult(
            doc=doc,
            plain_text=plain,
            raw_llm=raw_xml if self.config.preserve_raw else "",
            prompt_tokens=llm_response.prompt_tokens,
            output_tokens=llm_response.completion_tokens,
            duration_s=duration,
            theme=resolved_theme.value,
            tone=resolved_tone.value,
            warnings=warnings,
            was_truncated=was_truncated,
        )

    def health_check(self) -> dict:
        """
        Verify the Ollama server and model are available.

        Returns a dict with keys: 'server_ok', 'model_ok', 'model', 'error'.
        """
        result = {"server_ok": False, "model_ok": False, "model": self.config.model, "error": None}
        try:
            self._client.health_check()
            result["server_ok"] = True
            self._client.verify_model(self.config.model)
            result["model_ok"] = True
        except OllamaConnectionError as e:
            result["error"] = str(e)
        except OllamaModelNotFoundError as e:
            result["error"] = str(e)
        return result

    def supported_themes(self) -> list[str]:
        return self._prompt_builder.supported_themes()

    def supported_tones(self) -> list[str]:
        return self._prompt_builder.supported_tones()

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_client(self) -> OllamaClient:
        cfg = OllamaConfig(
            base_url=self.config.ollama_base_url,
            model=self.config.model,
            timeout=self.config.timeout,
            max_retries=self.config.max_retries,
            temperature=self.config.temperature,
            num_predict=self.config.max_output_tokens,
        )
        return OllamaClient(cfg)


# ---------------------------------------------------------------------------
# Module-level convenience factory
# ---------------------------------------------------------------------------

def create_transformer(
    model: str = "mistral",
    theme: Theme = Theme.HISTORIC,
    tone: ToneHint = ToneHint.AUTO,
    **kwargs,
) -> TextTransformer:
    """
    Convenience factory for quick construction.

    >>> transformer = create_transformer(model="llama3", theme=Theme.HISTORIC)
    >>> result = transformer.transform("Hello world.")
    """
    cfg = TransformerConfig(
        model=model,
        default_theme=theme,
        default_tone=tone,
        **kwargs,
    )
    return TextTransformer(config=cfg)


# ---------------------------------------------------------------------------
# Self-test (run: python -m engine.text_transformer)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    SAMPLE_TEXT = textwrap.dedent("""
        The research team has successfully developed a new algorithm that improves
        data processing speed by 40 percent. This breakthrough was achieved after
        three years of continuous experimentation and collaboration between multiple
        departments.  The lead scientist, Dr. Carter, expressed great excitement
        about the potential applications of this discovery in medicine, finance, and
        environmental monitoring.  The team plans to publish their findings next month
        and apply for several patents to protect the intellectual property.
    """).strip()

    print("=== TextTransformer Self-Test ===\n")
    print(f"Input text ({len(SAMPLE_TEXT.split())} words):\n{SAMPLE_TEXT}\n")
    print("─" * 60)

    transformer = create_transformer(model="mistral")

    # Health check
    hc = transformer.health_check()
    if not hc["server_ok"]:
        print(f"[ERROR] Ollama server unreachable: {hc['error']}")
        sys.exit(1)
    if not hc["model_ok"]:
        print(f"[ERROR] Model not available: {hc['error']}")
        sys.exit(1)
    print("[✓] Server and model OK\n")

    # Transform
    print("Transforming… (this may take 30–90s depending on hardware)\n")
    result = transformer.transform(
        raw_text=SAMPLE_TEXT,
        theme=Theme.HISTORIC,
        tone_hint=ToneHint.SCHOLARLY,
    )

    print(result.summary())
    print("\n" + "═" * 60)
    print(result.plain_text)
    print("═" * 60)

    if result.warnings:
        print("\nWarnings:")
        for w in result.warnings:
            print(f"  ⚠  {w}")


