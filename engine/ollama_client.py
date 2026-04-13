"""
engine/ollama_client.py
-----------------------
Handles all communication with the local Ollama LLM server.
Uses the Ollama HTTP REST API (http://localhost:11434) — no external calls.

Responsibilities:
  - Connection health checks
  - Model availability verification
  - Streaming and non-streaming completions
  - Retry logic with exponential backoff
  - Response parsing and error normalisation
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from typing import Generator, Optional
from urllib.error import URLError
from urllib.request import Request, urlopen
from urllib.parse import urljoin

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)


# ---------------------------------------------------------------------------
# Configuration dataclass
# ---------------------------------------------------------------------------
@dataclass
class OllamaConfig:
    """Runtime configuration for the Ollama client."""

    base_url: str = "http://localhost:11434"
    model: str = "mistral"                  # fallback: llama3
    timeout: int = 120                       # seconds per request
    max_retries: int = 3
    retry_backoff_base: float = 1.5          # exponential backoff multiplier
    temperature: float = 0.7
    top_p: float = 0.9
    top_k: int = 40
    repeat_penalty: float = 1.1
    num_predict: int = 2048                  # max tokens to generate
    stream: bool = False                     # streaming off by default


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------
class OllamaConnectionError(RuntimeError):
    """Raised when the Ollama server cannot be reached."""


class OllamaModelNotFoundError(RuntimeError):
    """Raised when the requested model is not available locally."""


class OllamaGenerationError(RuntimeError):
    """Raised when generation fails or returns an unexpected payload."""


class OllamaTimeoutError(RuntimeError):
    """Raised when a request exceeds the configured timeout."""


# ---------------------------------------------------------------------------
# Response wrapper
# ---------------------------------------------------------------------------
@dataclass
class CompletionResponse:
    """Normalised response from Ollama."""

    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_duration_ms: float = 0.0
    raw: dict = field(default_factory=dict)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __repr__(self) -> str:
        preview = self.text[:80].replace("\n", " ")
        return (
            f"<CompletionResponse model={self.model!r} "
            f"tokens={self.total_tokens} text={preview!r}…>"
        )


# ---------------------------------------------------------------------------
# Core client
# ---------------------------------------------------------------------------
class OllamaClient:
    """
    Production-grade, dependency-light client for the Ollama local LLM server.

    Uses only stdlib urllib so no extra pip installs are required beyond the
    project's own requirements.txt.  (The `requests` library can be swapped in
    trivially if preferred.)

    Usage
    -----
    >>> client = OllamaClient()
    >>> client.health_check()          # raises on failure
    >>> resp = client.generate("Rewrite this in medieval style: Hello world.")
    >>> print(resp.text)
    """

    def __init__(self, config: Optional[OllamaConfig] = None) -> None:
        self.config = config or OllamaConfig()
        self._generate_url = urljoin(self.config.base_url, "/api/generate")
        self._tags_url = urljoin(self.config.base_url, "/api/tags")
        self._chat_url = urljoin(self.config.base_url, "/api/chat")
        logger.info(
            "OllamaClient initialised → base_url=%s  model=%s",
            self.config.base_url,
            self.config.model,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def health_check(self) -> bool:
        """
        Verify the Ollama server is running and reachable.

        Returns True on success; raises OllamaConnectionError on failure.
        """
        try:
            raw = self._get(self._tags_url)
            logger.info("Ollama health check passed. Available models: %s",
                        [m.get("name") for m in raw.get("models", [])])
            return True
        except OllamaConnectionError:
            raise
        except Exception as exc:
            raise OllamaConnectionError(
                f"Ollama server unreachable at {self.config.base_url}. "
                "Make sure `ollama serve` is running."
            ) from exc

    def list_models(self) -> list[str]:
        """Return names of all locally available Ollama models."""
        try:
            raw = self._get(self._tags_url)
            return [m["name"] for m in raw.get("models", [])]
        except Exception as exc:
            raise OllamaConnectionError("Failed to list Ollama models.") from exc

    def verify_model(self, model: Optional[str] = None) -> bool:
        """
        Check that *model* (defaults to config.model) is available locally.

        Raises OllamaModelNotFoundError if the model is missing.
        """
        target = model or self.config.model
        available = self.list_models()
        # Ollama names include tags, e.g. "mistral:latest" — do a prefix match
        matches = [m for m in available if m.split(":")[0] == target.split(":")[0]]
        if not matches:
            raise OllamaModelNotFoundError(
                f"Model '{target}' not found locally.\n"
                f"Available: {available}\n"
                f"Run:  ollama pull {target}"
            )
        logger.info("Model '%s' verified (matched: %s).", target, matches)
        return True

    def generate(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> CompletionResponse:
        """
        Send a completion request to Ollama and return a CompletionResponse.

        Parameters
        ----------
        prompt      : The user / instruction prompt.
        system      : Optional system-level context injected before the prompt.
        model       : Override the default model from config.
        temperature : Override sampling temperature.
        max_tokens  : Override max tokens to generate.
        """
        payload = self._build_payload(
            prompt=prompt,
            system=system,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=False,
        )
        raw = self._post_with_retry(self._generate_url, payload)
        return self._parse_generate_response(raw)

    def generate_stream(
        self,
        prompt: str,
        system: Optional[str] = None,
        model: Optional[str] = None,
    ) -> Generator[str, None, None]:
        """
        Streaming variant — yields text chunks as they arrive from the model.

        Useful for Streamlit's `st.write_stream()` integration.
        """
        payload = self._build_payload(
            prompt=prompt,
            system=system,
            model=model,
            stream=True,
        )
        yield from self._stream_request(self._generate_url, payload)

    def chat(
        self,
        messages: list[dict],
        model: Optional[str] = None,
        system: Optional[str] = None,
    ) -> CompletionResponse:
        """
        Multi-turn chat interface.

        Parameters
        ----------
        messages : List of {"role": "user"|"assistant", "content": "…"} dicts.
        model    : Override the default model.
        system   : System prompt injected as the first message if provided.
        """
        all_messages = []
        if system:
            all_messages.append({"role": "system", "content": system})
        all_messages.extend(messages)

        payload = {
            "model": model or self.config.model,
            "messages": all_messages,
            "stream": False,
            "options": self._options_dict(),
        }
        raw = self._post_with_retry(self._chat_url, payload)
        return self._parse_chat_response(raw)

    # ------------------------------------------------------------------
    # Payload helpers
    # ------------------------------------------------------------------

    def _build_payload(
        self,
        prompt: str,
        system: Optional[str],
        model: Optional[str],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        stream: bool = False,
    ) -> dict:
        options = self._options_dict()
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens is not None:
            options["num_predict"] = max_tokens

        payload: dict = {
            "model": model or self.config.model,
            "prompt": prompt,
            "stream": stream,
            "options": options,
        }
        if system:
            payload["system"] = system
        return payload

    def _options_dict(self) -> dict:
        return {
            "temperature": self.config.temperature,
            "top_p": self.config.top_p,
            "top_k": self.config.top_k,
            "repeat_penalty": self.config.repeat_penalty,
            "num_predict": self.config.num_predict,
        }

    # ------------------------------------------------------------------
    # Response parsers
    # ------------------------------------------------------------------

    def _parse_generate_response(self, raw: dict) -> CompletionResponse:
        try:
            text = raw.get("response", "")
            if not text:
                raise OllamaGenerationError(
                    f"Empty response from model. Raw payload: {raw}"
                )
            return CompletionResponse(
                text=text,
                model=raw.get("model", self.config.model),
                prompt_tokens=raw.get("prompt_eval_count", 0),
                completion_tokens=raw.get("eval_count", 0),
                total_duration_ms=raw.get("total_duration", 0) / 1_000_000,
                raw=raw,
            )
        except KeyError as exc:
            raise OllamaGenerationError(
                f"Unexpected response structure: {exc}"
            ) from exc

    def _parse_chat_response(self, raw: dict) -> CompletionResponse:
        try:
            message = raw.get("message", {})
            text = message.get("content", "")
            if not text:
                raise OllamaGenerationError(
                    f"Empty chat response. Raw payload: {raw}"
                )
            return CompletionResponse(
                text=text,
                model=raw.get("model", self.config.model),
                prompt_tokens=raw.get("prompt_eval_count", 0),
                completion_tokens=raw.get("eval_count", 0),
                total_duration_ms=raw.get("total_duration", 0) / 1_000_000,
                raw=raw,
            )
        except KeyError as exc:
            raise OllamaGenerationError(
                f"Unexpected chat response structure: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # HTTP helpers (stdlib only — no external deps)
    # ------------------------------------------------------------------

    def _post_with_retry(self, url: str, payload: dict) -> dict:
        """POST with exponential backoff retry on transient failures."""
        last_exc: Exception = RuntimeError("No attempts made.")
        for attempt in range(1, self.config.max_retries + 1):
            try:
                return self._post(url, payload)
            except OllamaTimeoutError:
                raise  # timeouts are not retriable
            except (OllamaConnectionError, OllamaGenerationError) as exc:
                last_exc = exc
                if attempt < self.config.max_retries:
                    wait = self.config.retry_backoff_base ** attempt
                    logger.warning(
                        "Attempt %d/%d failed (%s). Retrying in %.1fs…",
                        attempt, self.config.max_retries, exc, wait,
                    )
                    time.sleep(wait)
        raise last_exc

    def _post(self, url: str, payload: dict) -> dict:
        body = json.dumps(payload).encode("utf-8")
        req = Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=self.config.timeout) as resp:
                raw_bytes = resp.read()
        except TimeoutError as exc:
            raise OllamaTimeoutError(
                f"Request to {url} timed out after {self.config.timeout}s."
            ) from exc
        except URLError as exc:
            raise OllamaConnectionError(
                f"Cannot reach Ollama at {url}: {exc.reason}. "
                "Is `ollama serve` running?"
            ) from exc

        try:
            return json.loads(raw_bytes.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise OllamaGenerationError(
                f"Non-JSON response from Ollama: {raw_bytes[:200]}"
            ) from exc

    def _get(self, url: str) -> dict:
        req = Request(url, method="GET")
        try:
            with urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except URLError as exc:
            raise OllamaConnectionError(
                f"Cannot reach Ollama at {url}: {exc.reason}"
            ) from exc

    def _stream_request(
        self, url: str, payload: dict
    ) -> Generator[str, None, None]:
        """
        Send a streaming POST and yield text tokens as they arrive.
        Each NDJSON line from Ollama is {"response": "token", "done": false}.
        """
        body = json.dumps(payload).encode("utf-8")
        req = Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=self.config.timeout) as resp:
                for line in resp:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    token = chunk.get("response", "")
                    if token:
                        yield token
                    if chunk.get("done", False):
                        break
        except URLError as exc:
            raise OllamaConnectionError(
                f"Streaming connection failed: {exc.reason}"
            ) from exc


# ---------------------------------------------------------------------------
# Module-level convenience singleton
# ---------------------------------------------------------------------------
_default_client: Optional[OllamaClient] = None


def get_client(config: Optional[OllamaConfig] = None) -> OllamaClient:
    """
    Return a module-level singleton OllamaClient.

    Pass *config* on the first call to customise settings; subsequent calls
    return the cached instance regardless of the argument.
    """
    global _default_client
    if _default_client is None:
        _default_client = OllamaClient(config)
    return _default_client


def reset_client() -> None:
    """Force recreation of the singleton on next `get_client()` call."""
    global _default_client
    _default_client = None


# ---------------------------------------------------------------------------
# Quick self-test (run: python -m engine.ollama_client)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import sys

    cfg = OllamaConfig(model="mistral", timeout=60)
    client = OllamaClient(cfg)

    print("=== Ollama Client Self-Test ===\n")

    # 1. Health check
    print("[1] Health check …", end=" ", flush=True)
    try:
        client.health_check()
        print("PASSED ✓")
    except OllamaConnectionError as e:
        print(f"FAILED ✗\n  {e}")
        sys.exit(1)

    # 2. List models
    print("[2] Available models:", client.list_models())

    # 3. Verify model
    print(f"[3] Verifying model '{cfg.model}' …", end=" ", flush=True)
    try:
        client.verify_model()
        print("FOUND ✓")
    except OllamaModelNotFoundError as e:
        print(f"NOT FOUND ✗\n  {e}")
        sys.exit(1)

    # 4. Simple generation
    print("[4] Test generation …")
    resp = client.generate(
        prompt="Say 'Hello, World!' in exactly three words.",
        temperature=0.1,
        max_tokens=20,
    )
    print(f"    Response: {resp.text.strip()!r}")
    print(f"    Tokens  : prompt={resp.prompt_tokens}  completion={resp.completion_tokens}")
    print(f"    Duration: {resp.total_duration_ms:.1f} ms")
    print("\nAll tests passed ✓")

    def is_running(self) -> bool:
     try:
        import requests
        response = requests.get("http://localhost:11434")
        return response.status_code == 200
     except:
        return False