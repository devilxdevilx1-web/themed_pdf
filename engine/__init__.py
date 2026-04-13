"""
engine/
-------
Core AI transformation engine for the Themed PDF Generator.

Public API
----------
    from engine import TextTransformer, TransformerConfig, TransformResult
    from engine import Theme, ToneHint
    from engine import create_transformer
    from engine import OllamaClient, OllamaConfig
    from engine import PromptBuilder, PromptPackage
    from engine import ManuscriptDoc, Section, Paragraph
    from engine import DecorationPipeline, SeparatorStyle

All external callers (controller, tests, CLI) should import from here
and not from submodules directly, to keep the internal structure flexible.
"""

from engine.ollama_client import (
    OllamaClient,
    OllamaConfig,
    OllamaConnectionError,
    OllamaGenerationError,
    OllamaModelNotFoundError,
    OllamaTimeoutError,
    CompletionResponse,
    get_client,
    reset_client,
)

from engine.prompt_builder import (
    Theme,
    ToneHint,
    PromptBuilder,
    PromptBuilderConfig,
    PromptPackage,
    estimate_output_tokens,
    truncate_for_context,
    register_strategy,
)

from engine.decorators import (
    ManuscriptDoc,
    Section,
    Paragraph,
    Symbols,
    SeparatorStyle,
    DecorationPipeline,
    render_plain_text,
)

from engine.text_transformer import (
    TextTransformer,
    TransformerConfig,
    TransformResult,
    ManuscriptXMLParser,
    create_transformer,
)

__all__ = [
    # Ollama client
    "OllamaClient",
    "OllamaConfig",
    "OllamaConnectionError",
    "OllamaGenerationError",
    "OllamaModelNotFoundError",
    "OllamaTimeoutError",
    "CompletionResponse",
    "get_client",
    "reset_client",
    # Prompt builder
    "Theme",
    "ToneHint",
    "PromptBuilder",
    "PromptBuilderConfig",
    "PromptPackage",
    "estimate_output_tokens",
    "truncate_for_context",
    "register_strategy",
    # Decorators / DOM
    "ManuscriptDoc",
    "Section",
    "Paragraph",
    "Symbols",
    "SeparatorStyle",
    "DecorationPipeline",
    "render_plain_text",
    # Transformer
    "TextTransformer",
    "TransformerConfig",
    "TransformResult",
    "ManuscriptXMLParser",
    "create_transformer",
]

__version__ = "1.0.0"