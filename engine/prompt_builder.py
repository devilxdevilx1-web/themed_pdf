"""
engine/prompt_builder.py
------------------------
Responsible for constructing high-quality, structured prompts that instruct
the local LLM to transform plain text into themed output.

Design goals
------------
* Clear separation between SYSTEM context and USER instruction.
* Deterministic output format enforced via XML-tag conventions so the
  downstream parser can reliably extract structured content.
* Prompt templates are version-stamped so future changes are traceable.
* Supports multiple themes (historic is the first; architecture is open to
  extension via ThemePromptStrategy subclasses).
"""

from __future__ import annotations

import textwrap
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------

class Theme(str, Enum):
    HISTORIC = "historic"
    # Reserved for future themes — extend here without touching other modules
    # GOTHIC    = "gothic"
    # FUTURISTIC = "futuristic"
    # CELESTIAL = "celestial"


class ToneHint(str, Enum):
    """Optional caller-supplied tone guidance to fine-tune the prompt."""
    SOLEMN = "solemn"
    HEROIC = "heroic"
    MYSTICAL = "mystical"
    SCHOLARLY = "scholarly"
    ROYAL = "royal"
    AUTO = "auto"           # let the model decide


# ---------------------------------------------------------------------------
# Prompt result
# ---------------------------------------------------------------------------

@dataclass
class PromptPackage:
    """Everything needed to send one LLM request."""

    system: str
    user: str
    theme: Theme
    tone_hint: ToneHint
    version: str = "1.0"

    def render(self) -> str:
        """Debug helper — show the full prompt as it will reach the model."""
        return (
            f"=== SYSTEM ===\n{self.system}\n\n"
            f"=== USER ===\n{self.user}"
        )

    @property
    def estimated_token_count(self) -> int:
        """Very rough estimate: 1 token ≈ 4 characters."""
        return (len(self.system) + len(self.user)) // 4


# ---------------------------------------------------------------------------
# Abstract base strategy
# ---------------------------------------------------------------------------

class ThemePromptStrategy(ABC):
    """
    Abstract base for theme-specific prompt construction.

    Each theme subclass implements:
      - `system_prompt()`  → sets the LLM's persona / context
      - `user_prompt()`    → encodes the actual transformation instruction
    """

    PROMPT_VERSION = "1.0"

    @abstractmethod
    def system_prompt(self, tone_hint: ToneHint) -> str: ...

    @abstractmethod
    def user_prompt(
        self,
        raw_text: str,
        tone_hint: ToneHint,
        extra_instructions: Optional[str],
    ) -> str: ...

    def build(
        self,
        raw_text: str,
        tone_hint: ToneHint = ToneHint.AUTO,
        extra_instructions: Optional[str] = None,
    ) -> PromptPackage:
        return PromptPackage(
            system=self.system_prompt(tone_hint),
            user=self.user_prompt(raw_text, tone_hint, extra_instructions),
            theme=self._theme(),
            tone_hint=tone_hint,
            version=self.PROMPT_VERSION,
        )

    @abstractmethod
    def _theme(self) -> Theme: ...


# ---------------------------------------------------------------------------
# Historic theme strategy
# ---------------------------------------------------------------------------

class HistoricThemeStrategy(ThemePromptStrategy):
    """
    Transforms input text into a richly decorated medieval / ancient manuscript
    style, with precise XML tagging so the renderer can apply correct styles.

    Output format contract
    ----------------------
    The model is instructed to wrap content in:

        <manuscript>…</manuscript>         — the entire output
        <title>…</title>                   — document title (if detectable)
        <section>…</section>               — major section (can be multiple)
        <para>…</para>                     — paragraph within a section
        <dropcap>X</dropcap>               — very first letter of each section
        <ornate>word</ornate>              — important / elevated words
        <separator/>                       — decorative break (⚔ ✦ ⚔)
        <verse>…</verse>                   — poetic / verse passages
        <marginnote>…</marginnote>         — scholarly aside / gloss
    """

    PROMPT_VERSION = "1.1"

    # Tone modifier lookup — injected into the system prompt
    _TONE_MODIFIERS: dict[ToneHint, str] = {
        ToneHint.SOLEMN:    "grave and solemn, befitting a funeral decree or royal proclamation of mourning",
        ToneHint.HEROIC:    "bold and heroic, as though recounting the deeds of legendary warriors",
        ToneHint.MYSTICAL:  "arcane and mystical, as penned by an ancient order of sorcerers",
        ToneHint.SCHOLARLY: "precise and scholarly, as written by a learned monk in an abbey scriptorium",
        ToneHint.ROYAL:     "regal and majestic, befitting a royal court charter sealed with wax",
        ToneHint.AUTO:      "naturally suited to the content, drawing upon the full range of medieval expression",
    }

    def _theme(self) -> Theme:
        return Theme.HISTORIC

    # ------------------------------------------------------------------
    # System prompt
    # ------------------------------------------------------------------

    def system_prompt(self, tone_hint: ToneHint) -> str:
        tone_description = self._TONE_MODIFIERS.get(tone_hint, self._TONE_MODIFIERS[ToneHint.AUTO])
        return textwrap.dedent(f"""
            Thou art a master illuminator and scribe of the High Middle Ages, keeper of sacred manuscripts
            in the great scriptorium of the Abbey of St. Aldric.  Thy quill hath transcribed royal charters,
            monastic chronicles, and ancient verse for five and forty years.

            Thy sacred duty in this task is to receive plain, modern text and recast it entirely in the
            language, structure, and spirit of a genuine medieval manuscript — {tone_description}.

            ═══════════════════════════════════════════════════════════════
            LAWS OF TRANSFORMATION — THOU MUST OBEY ALL
            ═══════════════════════════════════════════════════════════════

            I.  LANGUAGE
                • Replace modern words with medieval / archaic equivalents wherever possible.
                  Examples: "very" → "most exceeding", "because" → "for that", "said" → "spake",
                  "is" → "doth be", "you" → "thee / thou / thine", "we" → "we of this realm".
                • Use inversion naturally: "It is written" → "Written it is hereupon".
                • Favour Latinate and French-derived vocabulary over Germanic.
                • Sentence structure: longer, clause-heavy, with subordinate clauses joined by
                  "whereupon", "thereof", "hitherto", "notwithstanding", "aforementioned".

            II. STRUCTURE
                • Identify the TITLE or chief subject of the text and place it in <title>…</title>.
                • Divide the content into logical SECTIONS, each wrapped in <section>…</section>.
                • Each section contains one or more <para>…</para> blocks.
                • Mark the very first letter of each section's first paragraph with <dropcap>X</dropcap>.
                • Separate sections with <separator/> tags.
                • If the content contains a list or enumeration, recast it as an ordered proclamation:
                  "Firstly, … Secondly, … And thirdly, …"

            III. ORNATE WORDS
                • Identify 2–6 *key nouns or significant verbs* per paragraph and wrap them in
                  <ornate>…</ornate>. These are words the illuminator would paint in gold leaf.
                • Do NOT ornate common filler words.  Choose only the most thematically weighty terms.

            IV.  POETIC PASSAGES
                • If the original text contains figurative language, metaphor, or emotional content,
                  optionally recast a portion as a short verse (2–6 lines) inside <verse>…</verse>.

            V.   MARGINAL GLOSSES
                • Add one or two short <marginnote>…</marginnote> entries — scholarly asides or
                  Latin-flavoured observations — as a real medieval scribe might add in the margins.
                  Keep each gloss under 15 words.

            VI.  FIDELITY
                • Preserve ALL meaning from the original.  Do not invent facts or omit information.
                • The transformation is cosmetic and linguistic, not editorial.

            VII. OUTPUT FORMAT — CRITICAL
                • Output ONLY the XML-tagged manuscript.  No preamble, no explanation, no markdown.
                • Begin immediately with <manuscript> and end with </manuscript>.
                • Every piece of text must be inside the appropriate tag.
                • Do NOT include any text outside the <manuscript> block.

            ═══════════════════════════════════════════════════════════════
        """).strip()

    # ------------------------------------------------------------------
    # User prompt
    # ------------------------------------------------------------------

    def user_prompt(
        self,
        raw_text: str,
        tone_hint: ToneHint,
        extra_instructions: Optional[str],
    ) -> str:
        tone_label = tone_hint.value.upper() if tone_hint != ToneHint.AUTO else "AUTO-DETECT"

        extra_block = ""
        if extra_instructions:
            extra_block = f"\n\nADDITIONAL SCRIBE INSTRUCTIONS:\n{extra_instructions.strip()}\n"

        return textwrap.dedent(f"""
            TONE DIRECTIVE: {tone_label}

            ────────────────────────────────────
            ORIGINAL TEXT TO TRANSFORM:
            ────────────────────────────────────
            {raw_text.strip()}
            ────────────────────────────────────
            {extra_block}
            Begin the manuscript now.  Remember: output ONLY the <manuscript>…</manuscript> XML block.
        """).strip()


# ---------------------------------------------------------------------------
# Prompt builder registry — maps Theme → Strategy
# ---------------------------------------------------------------------------

_STRATEGY_REGISTRY: dict[Theme, type[ThemePromptStrategy]] = {
    Theme.HISTORIC: HistoricThemeStrategy,
}


def register_strategy(theme: Theme, strategy_cls: type[ThemePromptStrategy]) -> None:
    """
    Register a custom ThemePromptStrategy for a new theme at runtime.

    Example
    -------
    >>> register_strategy(Theme.GOTHIC, MyGothicStrategy)
    """
    _STRATEGY_REGISTRY[theme] = strategy_cls


# ---------------------------------------------------------------------------
# Main public interface
# ---------------------------------------------------------------------------

@dataclass
class PromptBuilderConfig:
    """Configuration for the PromptBuilder."""
    default_theme: Theme = Theme.HISTORIC
    default_tone: ToneHint = ToneHint.AUTO


class PromptBuilder:
    """
    Stateless factory that constructs a PromptPackage for any registered theme.

    Usage
    -----
    >>> builder = PromptBuilder()
    >>> pkg = builder.build(
    ...     raw_text="The meeting was productive.",
    ...     theme=Theme.HISTORIC,
    ...     tone_hint=ToneHint.SCHOLARLY,
    ... )
    >>> print(pkg.render())
    """

    def __init__(self, config: Optional[PromptBuilderConfig] = None) -> None:
        self.config = config or PromptBuilderConfig()

    def build(
        self,
        raw_text: str,
        theme: Optional[Theme] = None,
        tone_hint: Optional[ToneHint] = None,
        extra_instructions: Optional[str] = None,
    ) -> PromptPackage:
        """
        Construct and return a PromptPackage for the given theme.

        Parameters
        ----------
        raw_text           : The plain text to transform.
        theme              : Target theme (defaults to config.default_theme).
        tone_hint          : Tonal guidance for the LLM.
        extra_instructions : Freeform additional constraints appended to user prompt.
        """
        resolved_theme = theme or self.config.default_theme
        resolved_tone = tone_hint or self.config.default_tone

        if not raw_text or not raw_text.strip():
            raise ValueError("raw_text must not be empty.")

        strategy_cls = _STRATEGY_REGISTRY.get(resolved_theme)
        if strategy_cls is None:
            available = [t.value for t in _STRATEGY_REGISTRY]
            raise NotImplementedError(
                f"No prompt strategy registered for theme '{resolved_theme.value}'. "
                f"Available: {available}"
            )

        strategy = strategy_cls()
        pkg = strategy.build(
            raw_text=raw_text,
            tone_hint=resolved_tone,
            extra_instructions=extra_instructions,
        )
        return pkg

    def supported_themes(self) -> list[str]:
        """Return a list of theme names that have registered strategies."""
        return [t.value for t in _STRATEGY_REGISTRY]

    def supported_tones(self) -> list[str]:
        """Return a list of available tone hints."""
        return [t.value for t in ToneHint]


# ---------------------------------------------------------------------------
# Utility: character/word count helpers for prompt budgeting
# ---------------------------------------------------------------------------

def estimate_output_tokens(raw_text: str, expansion_factor: float = 2.2) -> int:
    """
    Rough estimate of how many tokens the LLM will produce.

    Medieval transformation tends to expand text significantly (more clauses,
    Latin phrases, ornamental language).  Default factor: 2.2×.
    """
    input_tokens = len(raw_text.split())
    return int(input_tokens * expansion_factor)


def truncate_for_context(
    raw_text: str,
    max_input_tokens: int = 1500,
    words_per_token: float = 0.75,
) -> tuple[str, bool]:
    """
    Truncate raw_text so the prompt fits within model context limits.

    Returns (possibly_truncated_text, was_truncated).
    """
    max_words = int(max_input_tokens * words_per_token)
    words = raw_text.split()
    if len(words) <= max_words:
        return raw_text, False
    truncated = " ".join(words[:max_words])
    return truncated, True


# ---------------------------------------------------------------------------
# Self-test (run: python -m engine.prompt_builder)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    sample = (
        "The quarterly earnings report showed strong growth across all divisions. "
        "Revenue increased by 23% compared to last year, driven primarily by "
        "the new product lines launched in March.  The board is very pleased "
        "with these results and expects continued expansion into new markets."
    )

    builder = PromptBuilder()
    print(f"Supported themes : {builder.supported_themes()}")
    print(f"Supported tones  : {builder.supported_tones()}")
    print()

    for tone in [ToneHint.SCHOLARLY, ToneHint.HEROIC, ToneHint.ROYAL]:
        pkg = builder.build(
            raw_text=sample,
            theme=Theme.HISTORIC,
            tone_hint=tone,
        )
        print(f"{'─'*60}")
        print(f"Theme: {pkg.theme.value}  |  Tone: {pkg.tone_hint.value}  |  Version: {pkg.version}")
        print(f"Estimated tokens (input): {pkg.estimated_token_count}")
        print(f"Estimated output tokens : {estimate_output_tokens(sample)}")
        print(f"\nSYSTEM PROMPT (first 200 chars):\n{pkg.system[:200]}…")
        print(f"\nUSER PROMPT:\n{pkg.user}")
        print()