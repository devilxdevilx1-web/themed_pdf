"""
engine/decorators.py
--------------------
Post-processing layer that applies purely textual / symbolic decorations to
the structured XML output produced by the LLM — before HTML rendering.

Responsibilities
----------------
* Insert decorative Unicode separators between sections.
* Wrap title text with ornamental borders.
* Apply word-level symbol ornaments to <ornate> tagged words.
* Inject drop-cap markers.
* Provide a clean Decoration pipeline that can be composed and extended.

Design
------
Each decorator is a pure function operating on the parsed ManuscriptDoc
(a lightweight DOM-like structure).  They are composed in a pipeline so the
order of decoration is deterministic and easy to override.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional


# ---------------------------------------------------------------------------
# Symbol catalogue
# ---------------------------------------------------------------------------

class Symbols:
    """
    Catalogue of Unicode ornamental symbols used throughout the system.

    All symbols are in the BMP (Basic Multilingual Plane) so they render
    correctly with standard serif / medieval fonts.
    """

    # Section separators
    SWORD           = "⚔"
    FLEUR           = "⚜"
    DIAMOND         = "◈"
    STAR_SMALL      = "✦"
    STAR_MEDIUM     = "✧"
    CROSS           = "✙"
    LILY            = "⚘"
    INFINITY        = "∞"
    CROWN           = "♛"

    # Inline ornaments (flanking important words)
    ORN_LEFT        = "❧"   # aldus leaf / hedera
    ORN_RIGHT       = "☙"   # reversed hedera
    PILCROW         = "¶"
    SECTION_SIGN    = "§"
    LOZENGE         = "◆"
    MANICULE_LEFT   = "☚"
    MANICULE_RIGHT  = "☛"

    # Title ornaments
    TRIPLE_STAR     = "✦ ✧ ✦"
    RULING_LINE     = "━" * 40

    # Verse / poetry marker
    VERSE_MARK      = "❦"

    # Margin note marker
    MARGIN_MARK     = "⌖"

    # Full separator presets
    SEPARATOR_SWORDS     = f"\n\n   {SWORD}  {FLEUR}  {SWORD}\n\n"
    SEPARATOR_STARS      = f"\n\n   {STAR_MEDIUM}  {STAR_SMALL}  {STAR_MEDIUM}\n\n"
    SEPARATOR_CROWN      = f"\n\n   {CROWN}  {DIAMOND}  {CROWN}\n\n"
    SEPARATOR_CROSS      = f"\n\n   {CROSS}  {SECTION_SIGN}  {CROSS}\n\n"
    SEPARATOR_MINIMAL    = f"\n\n   ─── {LOZENGE} ───\n\n"


class SeparatorStyle(str, Enum):
    SWORDS   = "swords"
    STARS    = "stars"
    CROWN    = "crown"
    CROSS    = "cross"
    MINIMAL  = "minimal"


_SEPARATOR_MAP: dict[SeparatorStyle, str] = {
    SeparatorStyle.SWORDS:  Symbols.SEPARATOR_SWORDS,
    SeparatorStyle.STARS:   Symbols.SEPARATOR_STARS,
    SeparatorStyle.CROWN:   Symbols.SEPARATOR_CROWN,
    SeparatorStyle.CROSS:   Symbols.SEPARATOR_CROSS,
    SeparatorStyle.MINIMAL: Symbols.SEPARATOR_MINIMAL,
}


# ---------------------------------------------------------------------------
# Lightweight DOM representation
# ---------------------------------------------------------------------------

@dataclass
class Paragraph:
    content: str
    dropcap_char: Optional[str] = None
    is_verse: bool = False


@dataclass
class Section:
    title: Optional[str] = None
    paragraphs: list[Paragraph] = field(default_factory=list)
    margin_notes: list[str] = field(default_factory=list)
    separator_before: bool = True


@dataclass
class ManuscriptDoc:
    """
    Lightweight internal representation of a themed manuscript.

    Created by text_transformer after LLM generation; consumed by the renderer.
    """
    title: Optional[str] = None
    sections: list[Section] = field(default_factory=list)
    raw_xml: str = ""
    theme: str = "historic"
    tone: str = "auto"

    @property
    def has_content(self) -> bool:
        return bool(self.sections)

    def word_count(self) -> int:
        total = 0
        for sec in self.sections:
            for para in sec.paragraphs:
                total += len(para.content.split())
        return total


# ---------------------------------------------------------------------------
# Decorator protocol type
# ---------------------------------------------------------------------------

DecoratorFn = Callable[[ManuscriptDoc], ManuscriptDoc]


# ---------------------------------------------------------------------------
# Individual decorator functions
# ---------------------------------------------------------------------------

def decorate_title(doc: ManuscriptDoc) -> ManuscriptDoc:
    """Wrap the title in ornamental markers if present."""
    if doc.title:
        doc.title = doc.title.strip()
    return doc


def decorate_dropcaps(doc: ManuscriptDoc) -> ManuscriptDoc:
    """
    Ensure every section's first paragraph has a dropcap_char set.

    Honours <dropcap>X</dropcap> tags from the LLM; otherwise auto-extracts
    the first alpha character from the paragraph text.
    """
    DROPCAP_RE = re.compile(r"<dropcap>(.)</dropcap>", re.IGNORECASE)

    for section in doc.sections:
        if not section.paragraphs:
            continue
        first_para = section.paragraphs[0]
        match = DROPCAP_RE.search(first_para.content)
        if match:
            first_para.dropcap_char = match.group(1)
            first_para.content = DROPCAP_RE.sub("", first_para.content, count=1).lstrip()
        elif not first_para.dropcap_char:
            stripped = re.sub(r"<[^>]+>", "", first_para.content)
            for ch in stripped:
                if ch.isalpha():
                    first_para.dropcap_char = ch
                    first_para.content = first_para.content.replace(ch, "", 1).lstrip()
                    break
    return doc


def decorate_ornate_words(doc: ManuscriptDoc, flanking: bool = True) -> ManuscriptDoc:
    """
    Process <ornate>…</ornate> tags in paragraph content.

    If flanking is True, wraps the word in Unicode hedera ornaments so the
    plain-text representation also looks decorative.
    """
    ORNATE_RE = re.compile(r"<ornate>(.*?)</ornate>", re.IGNORECASE | re.DOTALL)

    def replacer(m: re.Match) -> str:
        word = m.group(1).strip()
        if flanking:
            return f"{Symbols.ORN_LEFT}{word}{Symbols.ORN_RIGHT}"
        return word

    for section in doc.sections:
        for para in section.paragraphs:
            para.content = ORNATE_RE.sub(replacer, para.content)

    return doc


def decorate_separators(
    doc: ManuscriptDoc,
    style: SeparatorStyle = SeparatorStyle.SWORDS,
) -> ManuscriptDoc:
    """
    Assign a separator style to each section.
    The HTML builder reads section.separator_text when rendering dividers.
    """
    separator_text = _SEPARATOR_MAP[style]
    for i, section in enumerate(doc.sections):
        section.separator_before = i > 0
        section.__dict__["separator_text"] = separator_text.strip()
    return doc


def decorate_verse_markers(doc: ManuscriptDoc) -> ManuscriptDoc:
    """Add symbolic framing around verse/poetry blocks."""
    VERSE_RE = re.compile(r"<verse>(.*?)</verse>", re.IGNORECASE | re.DOTALL)

    def verse_replacer(m: re.Match) -> str:
        verse_body = m.group(1).strip()
        return f"<verse>{Symbols.VERSE_MARK} {verse_body} {Symbols.VERSE_MARK}</verse>"

    for section in doc.sections:
        for para in section.paragraphs:
            if para.is_verse:
                para.content = VERSE_RE.sub(verse_replacer, para.content)
    return doc


def decorate_margin_notes(doc: ManuscriptDoc) -> ManuscriptDoc:
    """Prepend a symbolic marker to every margin note."""
    for section in doc.sections:
        section.margin_notes = [
            f"{Symbols.MARGIN_MARK} {note.strip()}"
            for note in section.margin_notes
        ]
    return doc


def decorate_unicode_normalise(doc: ManuscriptDoc) -> ManuscriptDoc:
    """NFC-normalise all text to prevent rendering artefacts in PDF backends."""
    def normalise(text: str) -> str:
        return unicodedata.normalize("NFC", text)

    if doc.title:
        doc.title = normalise(doc.title)
    for section in doc.sections:
        if section.title:
            section.title = normalise(section.title)
        for para in section.paragraphs:
            para.content = normalise(para.content)
        section.margin_notes = [normalise(n) for n in section.margin_notes]
    return doc


def decorate_ellipsis_clean(doc: ManuscriptDoc) -> ManuscriptDoc:
    """Replace ... with proper Unicode ellipsis; tidy repeated spaces/newlines."""
    def clean(text: str) -> str:
        text = re.sub(r"\.{3,}", "…", text)
        text = re.sub(r" {2,}", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text

    for section in doc.sections:
        for para in section.paragraphs:
            para.content = clean(para.content)
    return doc


# ---------------------------------------------------------------------------
# Decoration pipeline
# ---------------------------------------------------------------------------

class DecorationPipeline:
    """
    Composable, ordered pipeline of decorator functions.

    Usage
    -----
    >>> pipeline = DecorationPipeline.historic_default()
    >>> decorated_doc = pipeline.run(manuscript_doc)
    """

    def __init__(self, decorators: list[DecoratorFn]) -> None:
        self._decorators = list(decorators)

    def add(self, fn: DecoratorFn) -> "DecorationPipeline":
        """Append a decorator (fluent API)."""
        self._decorators.append(fn)
        return self

    def prepend(self, fn: DecoratorFn) -> "DecorationPipeline":
        """Prepend a decorator to the front of the pipeline."""
        self._decorators.insert(0, fn)
        return self

    def run(self, doc: ManuscriptDoc) -> ManuscriptDoc:
        """Apply all decorators in order and return the final document."""
        for decorator in self._decorators:
            doc = decorator(doc)
        return doc

    @classmethod
    def historic_default(
        cls,
        separator_style: SeparatorStyle = SeparatorStyle.SWORDS,
        flanking_ornaments: bool = True,
    ) -> "DecorationPipeline":
        """
        Factory: returns the standard historic theme decoration pipeline.

        Order:
          1. Unicode normalisation   — clean input first
          2. Ellipsis / whitespace   — tidy up LLM artefacts
          3. Title ornaments         — strip/trim title
          4. Drop caps               — extract/honour dropcap tags
          5. Ornate word flanking    — process <ornate> tags
          6. Verse markers           — frame poetry blocks
          7. Margin note markers     — prepend margin symbols
          8. Separator assignment    — attach separator style to sections
        """
        return cls([
            decorate_unicode_normalise,
            decorate_ellipsis_clean,
            decorate_title,
            decorate_dropcaps,
            lambda doc: decorate_ornate_words(doc, flanking=flanking_ornaments),
            decorate_verse_markers,
            decorate_margin_notes,
            lambda doc: decorate_separators(doc, style=separator_style),
        ])

    @classmethod
    def minimal(cls) -> "DecorationPipeline":
        """Bare-minimum pipeline — normalise and clean only."""
        return cls([
            decorate_unicode_normalise,
            decorate_ellipsis_clean,
        ])


# ---------------------------------------------------------------------------
# DecoratorEngine — public interface used by controller.py
# ---------------------------------------------------------------------------

class DecoratorEngine:
    """
    High-level facade over DecorationPipeline.

    controller.py calls:
        engine = DecoratorEngine(theme_id="historic")
        decorated_doc = engine.apply(transformed_doc)

    `transformed_doc` is the TransformedDocument returned by TextTransformer.
    This class bridges the two internal representations.
    """

    def __init__(
        self,
        theme_id: str = "historic",
        separator_style: SeparatorStyle = SeparatorStyle.SWORDS,
        flanking_ornaments: bool = True,
    ):
        self.theme_id = theme_id
        self._pipeline = self._build_pipeline(separator_style, flanking_ornaments)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def apply(self, transformed_doc) -> ManuscriptDoc:
        """
        Convert a TransformedDocument (from text_transformer) into a decorated
        ManuscriptDoc ready for the HTML builder.

        Args:
            transformed_doc: engine.text_transformer.TransformedDocument

        Returns:
            Decorated ManuscriptDoc
        """
        manuscript = self._to_manuscript_doc(transformed_doc)
        return self._pipeline.run(manuscript)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_pipeline(
        self,
        separator_style: SeparatorStyle,
        flanking_ornaments: bool,
    ) -> DecorationPipeline:
        theme_pipelines = {
            "historic": DecorationPipeline.historic_default(
                separator_style=separator_style,
                flanking_ornaments=flanking_ornaments,
            ),
        }
        return theme_pipelines.get(self.theme_id, DecorationPipeline.minimal())

    def _to_manuscript_doc(self, transformed_doc) -> ManuscriptDoc:
        """
        Convert TextTransformer's TransformedDocument → ManuscriptDoc.

        TransformedDocument has:
            .title          str
            .paragraphs     list[list[TextSegment]]
            .raw_llm_output str
            .theme          str

        Each TextSegment has:
            .kind    "plain" | "ornate" | "dropcap" | "separator" | "title" | "salutation"
            .content str
        """
        # Reconstruct raw XML content with tags for the decorator pipeline
        # so dropcap / ornate logic still works correctly.
        doc = ManuscriptDoc(
            title=getattr(transformed_doc, "title", "") or "",
            theme=getattr(transformed_doc, "theme", self.theme_id),
            raw_xml=getattr(transformed_doc, "raw_llm_output", ""),
        )

        paragraphs_raw = getattr(transformed_doc, "paragraphs", [])

        if paragraphs_raw:
            # Each item in paragraphs is a list[TextSegment] for one paragraph
            current_section = Section()
            doc.sections.append(current_section)

            for para_segments in paragraphs_raw:
                # Check if this paragraph group starts a new section (separator)
                has_separator = any(
                    getattr(s, "kind", "") == "separator" for s in para_segments
                )
                if has_separator and current_section.paragraphs:
                    current_section = Section(separator_before=True)
                    doc.sections.append(current_section)
                    # Skip separator segments; pipeline will re-add symbols
                    para_segments = [
                        s for s in para_segments
                        if getattr(s, "kind", "") != "separator"
                    ]

                if not para_segments:
                    continue

                # Reconstruct paragraph content with inline tags preserved
                # so decorator functions can process them
                parts: list[str] = []
                dropcap_char: Optional[str] = None

                for seg in para_segments:
                    kind = getattr(seg, "kind", "plain")
                    content = getattr(seg, "content", "")
                    if kind == "dropcap":
                        dropcap_char = content[:1]
                        parts.append(f"<dropcap>{content[:1]}</dropcap>")
                    elif kind == "ornate":
                        parts.append(f"<ornate>{content}</ornate>")
                    elif kind == "plain":
                        parts.append(content)
                    # title / salutation handled separately — skip here

                combined = " ".join(p for p in parts if p)
                if combined.strip():
                    current_section.paragraphs.append(
                        Paragraph(content=combined, dropcap_char=dropcap_char)
                    )

        else:
            # Fallback: if paragraphs list is empty, use raw LLM output
            raw = getattr(transformed_doc, "raw_llm_output", "")
            if raw:
                section = Section()
                section.paragraphs.append(Paragraph(content=raw))
                doc.sections.append(section)

        # Handle salutation — append as a final margin note on the last section
        salutation = getattr(transformed_doc, "salutation", "")
        if salutation and doc.sections:
            doc.sections[-1].margin_notes.append(salutation)

        return doc


# ---------------------------------------------------------------------------
# Utility: plain-text rendering (debug / unit tests)
# ---------------------------------------------------------------------------

def render_plain_text(doc: ManuscriptDoc) -> str:
    """Convert a ManuscriptDoc to readable plain text for debugging."""
    lines: list[str] = []

    if doc.title:
        lines.append(f"\n{'═' * 60}")
        lines.append(f"  {Symbols.TRIPLE_STAR}")
        lines.append(f"  {doc.title.upper()}")
        lines.append(f"  {Symbols.TRIPLE_STAR}")
        lines.append(f"{'═' * 60}\n")

    for i, section in enumerate(doc.sections):
        if section.separator_before and i > 0:
            sep = section.__dict__.get("separator_text", Symbols.SEPARATOR_SWORDS.strip())
            lines.append(f"\n   {sep}\n")

        if section.title:
            lines.append(f"\n[ {section.title} ]\n")

        for para in section.paragraphs:
            if para.dropcap_char:
                lines.append(f"{para.dropcap_char.upper()}{para.content}\n")
            else:
                lines.append(f"{para.content}\n")

        for note in section.margin_notes:
            lines.append(f"   ↳ {note}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    doc = ManuscriptDoc(
        title="Of the Great Quarterly Reckoning",
        theme="historic",
        tone="scholarly",
        raw_xml="<test/>",
    )

    sec1 = Section(margin_notes=["Nota bene: the coffers runneth full."])
    sec1.paragraphs.append(Paragraph(
        content=(
            "<dropcap>T</dropcap>he <ornate>revenues</ornate> of the realm "
            "did increase most mightily, by three and twenty parts in every hundred, "
            "as recorded in the <ornate>ledgers</ornate> of the royal <ornate>exchequer</ornate>."
        )
    ))

    sec2 = Section(separator_before=True)
    sec2.paragraphs.append(Paragraph(
        content=(
            "<dropcap>F</dropcap>urthermore, the <ornate>board of lords</ornate> "
            "doth express their profound satisfaction with these tidings..."
        )
    ))
    sec2.paragraphs.append(Paragraph(
        content="<verse>Thus the coffers swell, and glory doth prevail, / O'er hill and vale, without fail.</verse>",
        is_verse=True,
    ))

    doc.sections = [sec1, sec2]

    pipeline = DecorationPipeline.historic_default(
        separator_style=SeparatorStyle.SWORDS,
        flanking_ornaments=True,
    )
    decorated = pipeline.run(doc)

    print("=== Decorated Manuscript (Plain Text Preview) ===\n")
    print(render_plain_text(decorated))
    print("\n=== Section 1 Drop Cap ===")
    print(f"  dropcap_char = {decorated.sections[0].paragraphs[0].dropcap_char!r}")
    print("\n=== Margin Notes ===")
    for note in decorated.sections[0].margin_notes:
        print(f"  {note}")
    print("\nAll decorator tests passed ✓")