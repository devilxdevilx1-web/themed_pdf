"""
app/utils.py

Shared utility functions and classes for the UI + orchestration layer.

Covers:
- Input sanitisation
- File I/O helpers
- Session-state management helpers
- Progress/status messaging
- Timestamp & naming helpers
- System diagnostics
"""

from __future__ import annotations

import hashlib
import html
import logging
import os
import platform
import re
import shutil
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Text / Input Utilities
# ---------------------------------------------------------------------------

def sanitise_input(text: str, max_chars: int = 8_000) -> tuple[str, list[str]]:
    """
    Clean raw user input and return (clean_text, warnings).

    Actions:
    - Strip leading/trailing whitespace
    - Normalise unicode to NFC
    - Collapse runs of 3+ blank lines to double newline
    - Truncate to max_chars with warning
    - Strip null bytes and control characters (except newlines/tabs)
    """
    warnings: list[str] = []

    if not text:
        return "", []

    # Unicode normalisation
    text = unicodedata.normalize("NFC", text)

    # Remove null bytes and most control chars but preserve \n and \t
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)

    # Collapse excessive blank lines
    text = re.sub(r"\n{3,}", "\n\n", text)

    text = text.strip()

    if len(text) > max_chars:
        text = text[:max_chars]
        warnings.append(
            f"Input was truncated to {max_chars:,} characters to stay within the model's context window."
        )

    return text, warnings


def word_count(text: str) -> int:
    return len(text.split()) if text.strip() else 0


def char_count(text: str) -> int:
    return len(text)


def estimate_reading_time(text: str, wpm: int = 200) -> str:
    """Return human-readable reading time estimate."""
    wc = word_count(text)
    minutes = max(1, round(wc / wpm))
    return f"~{minutes} min read"


def truncate_preview(text: str, max_chars: int = 500, suffix: str = "…") -> str:
    """Truncate text for UI display."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + suffix


def escape_html(text: str) -> str:
    return html.escape(text)


# ---------------------------------------------------------------------------
# File I/O Utilities
# ---------------------------------------------------------------------------

def safe_filename(base: str, suffix: str = ".pdf") -> str:
    """
    Convert an arbitrary string into a safe cross-platform filename.
    Replaces non-alphanumeric characters with underscores.
    """
    clean = re.sub(r"[^\w\s-]", "", base, flags=re.UNICODE)
    clean = re.sub(r"[\s]+", "_", clean).strip("_-")
    clean = clean[:60] or "document"
    return f"{clean}{suffix}"


def timestamped_filename(prefix: str = "manuscript", ext: str = ".pdf") -> str:
    """Return a filename with a timestamp suffix."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{prefix}_{ts}{ext}"


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    logger.debug("Wrote %d bytes → %s", len(data), path)


def write_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding)
    logger.debug("Wrote text (%d chars) → %s", len(text), path)


def read_bytes(path: Path) -> Optional[bytes]:
    try:
        return path.read_bytes()
    except (FileNotFoundError, PermissionError) as exc:
        logger.error("Cannot read %s: %s", path, exc)
        return None


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def file_size_human(path: Path) -> str:
    """Return human-readable file size string."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        return "unknown"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def content_hash(data: bytes | str) -> str:
    """Return short SHA-256 hex digest for cache keying."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()[:16]


def cleanup_temp_dir(temp_dir: Path, max_age_seconds: int = 3600) -> int:
    """
    Delete files in temp_dir older than max_age_seconds.
    Returns number of files deleted.
    """
    deleted = 0
    now = time.time()
    if not temp_dir.exists():
        return 0
    for f in temp_dir.iterdir():
        if f.is_file():
            age = now - f.stat().st_mtime
            if age > max_age_seconds:
                try:
                    f.unlink()
                    deleted += 1
                except OSError:
                    pass
    if deleted:
        logger.debug("Cleaned up %d temp files from %s", deleted, temp_dir)
    return deleted


# ---------------------------------------------------------------------------
# Streamlit Session State Helpers
# ---------------------------------------------------------------------------

def st_get(key: str, default: Any = None) -> Any:
    """
    Safely retrieve a value from st.session_state.
    Import streamlit lazily to keep this module importable in non-Streamlit contexts.
    """
    try:
        import streamlit as st
        return st.session_state.get(key, default)
    except ImportError:
        return default


def st_set(key: str, value: Any) -> None:
    try:
        import streamlit as st
        st.session_state[key] = value
    except ImportError:
        pass


def st_clear(key: str) -> None:
    try:
        import streamlit as st
        if key in st.session_state:
            del st.session_state[key]
    except ImportError:
        pass


def st_init(defaults: dict[str, Any]) -> None:
    """Initialise session state keys that don't exist yet."""
    try:
        import streamlit as st
        for k, v in defaults.items():
            if k not in st.session_state:
                st.session_state[k] = v
    except ImportError:
        pass


# ---------------------------------------------------------------------------
# Progress / Status Messaging
# ---------------------------------------------------------------------------

class StepTimer:
    """
    Context manager that measures elapsed time for a named step
    and stores results for display.
    """
    def __init__(self, label: str):
        self.label = label
        self.elapsed_ms: float = 0.0
        self._start: float = 0.0

    def __enter__(self) -> "StepTimer":
        self._start = time.perf_counter()
        return self

    def __exit__(self, *_) -> None:
        self.elapsed_ms = (time.perf_counter() - self._start) * 1000

    def __str__(self) -> str:
        return f"{self.label}: {self.elapsed_ms:.0f} ms"


class PipelineProgress:
    """
    Tracks multi-step pipeline progress for Streamlit UI feedback.

    Usage:
        progress = PipelineProgress(["AI Transform", "Build HTML", "Render PDF"])
        with progress.step("AI Transform"):
            ...
    """

    def __init__(self, steps: list[str]):
        self.steps = steps
        self.timers: dict[str, StepTimer] = {}
        self._current: Optional[str] = None

    def step(self, name: str) -> StepTimer:
        timer = StepTimer(name)
        self.timers[name] = timer
        return timer

    def total_ms(self) -> float:
        return sum(t.elapsed_ms for t in self.timers.values())

    def summary(self) -> str:
        lines = ["Pipeline timing:"]
        for name, timer in self.timers.items():
            lines.append(f"  • {name}: {timer.elapsed_ms:.0f} ms")
        lines.append(f"  Total: {self.total_ms():.0f} ms")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# System Diagnostics
# ---------------------------------------------------------------------------

def check_dependency(name: str) -> bool:
    """Return True if a CLI tool is available on PATH."""
    return shutil.which(name) is not None


def python_package_installed(package: str) -> bool:
    """Return True if a Python package can be imported."""
    import importlib.util
    return importlib.util.find_spec(package) is not None


def get_system_info() -> dict[str, Any]:
    return {
        "platform": platform.system(),
        "python_version": sys.version.split()[0],
        "ollama_on_path": check_dependency("ollama"),
        "wkhtmltopdf_on_path": check_dependency("wkhtmltopdf"),
        "weasyprint_installed": python_package_installed("weasyprint"),
        "pdfkit_installed": python_package_installed("pdfkit"),
        "reportlab_installed": python_package_installed("reportlab"),
        "streamlit_installed": python_package_installed("streamlit"),
    }


def dependency_warnings(system_info: dict) -> list[str]:
    warnings = []

    try:
        from weasyprint import HTML  # force correct import
    except Exception as e:
        warnings.append(f"No PDF renderer found: {e}")

    return warnings


# ---------------------------------------------------------------------------
# Formatting Helpers
# ---------------------------------------------------------------------------

def ms_to_human(ms: float) -> str:
    """Convert milliseconds to a human-readable string."""
    if ms < 1000:
        return f"{ms:.0f} ms"
    return f"{ms / 1000:.1f} s"


def pluralise(count: int, singular: str, plural: Optional[str] = None) -> str:
    if plural is None:
        plural = singular + "s"
    return f"{count} {singular if count == 1 else plural}"


def format_file_info(path: Path) -> str:
    if not path.exists():
        return "File not found"
    size = file_size_human(path)
    mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%H:%M:%S")
    return f"{path.name}  •  {size}  •  saved {mtime}"
