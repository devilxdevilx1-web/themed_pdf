# Themed PDF Generator — Part 1: Core Engine

> Fully local AI-powered document transformation engine.
> Runs 100% offline via Ollama. No external APIs.

---

## Project Structure (All Three Parts)

```
themed_pdf/
├── engine/                     ← PART 1: Core AI Engine (this folder)
│   ├── __init__.py
│   ├── ollama_client.py        ← Ollama HTTP client (stdlib only)
│   ├── prompt_builder.py       ← Prompt construction + theme strategies
│   ├── decorators.py           ← Symbol/ornament decoration pipeline
│   └── text_transformer.py     ← Main orchestration pipeline
│
├── renderer/                   ← PART 2: Styling + PDF
│   ├── html_builder.py
│   ├── theme_engine.py
│   ├── pdf_generator.py
│   └── assets/
│
├── app/                        ← PART 3: Streamlit UI + Orchestration
│   ├── main.py
│   ├── controller.py
│   ├── config.py
│   └── utils.py
│
├── requirements.txt
└── README.md
```

---

## Prerequisites

### 1. Python environment

```bash
# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate          # macOS/Linux
# .venv\Scripts\activate           # Windows

# Install dependencies
pip install -r requirements.txt
```

### 2. Ollama (local LLM server)

```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh     # Linux/macOS
# Windows: download installer from https://ollama.com/download

# Start the server (runs on http://localhost:11434)
ollama serve

# Pull the model (in a separate terminal)
ollama pull mistral         # ~4 GB — recommended
# OR
ollama pull llama3          # ~4.7 GB — alternative
```

---

## Running Part 1 Self-Tests

Each module has a built-in self-test.  Run them in order:

```bash
# 1. Test Ollama connection and basic generation
python -m engine.ollama_client

# 2. Test prompt construction (no Ollama needed)
python -m engine.prompt_builder

# 3. Test decoration pipeline (no Ollama needed)
python -m engine.decorators

# 4. Full end-to-end pipeline test (requires Ollama)
python -m engine.text_transformer
```

---

## Architecture: Part 1

```
raw_text (user input)
        │
        ▼
┌───────────────────┐
│  PromptBuilder    │  ← builds system + user prompts
│  (prompt_builder) │     with medieval XML-tag instructions
└────────┬──────────┘
         │  PromptPackage
         ▼
┌───────────────────┐
│  OllamaClient     │  ← local HTTP call to Ollama server
│  (ollama_client)  │     retry logic, streaming support
└────────┬──────────┘
         │  raw XML string from LLM
         ▼
┌───────────────────┐
│  ManuscriptXML    │  ← fault-tolerant XML parser
│  Parser           │     builds ManuscriptDoc (DOM)
└────────┬──────────┘
         │  ManuscriptDoc
         ▼
┌───────────────────┐
│  DecorationPipe   │  ← applies Unicode ornaments,
│  (decorators)     │     dropcaps, separators, etc.
└────────┬──────────┘
         │  decorated ManuscriptDoc
         ▼
  TransformResult   ← returned to controller (Part 3)
```

---

## Key Design Decisions

| Decision | Rationale |
|----------|-----------|
| stdlib `urllib` for HTTP | Zero extra dependencies for engine; easy to swap for `requests` |
| XML output from LLM | Reliable structure extraction vs regex on free text |
| Fault-tolerant XML parser | LLMs occasionally produce slightly malformed XML |
| `ManuscriptDoc` DOM | Clean separation between AI output and rendering logic |
| `DecorationPipeline` | Composable, testable, extension-friendly |
| `ThemePromptStrategy` ABC | Open/closed: add themes without touching existing code |

---

## Extending with New Themes

```python
# 1. Add to Theme enum in prompt_builder.py
class Theme(str, Enum):
    HISTORIC   = "historic"
    GOTHIC     = "gothic"      # ← new

# 2. Implement the strategy
class GothicThemeStrategy(ThemePromptStrategy):
    def system_prompt(self, tone_hint): ...
    def user_prompt(self, raw_text, tone_hint, extra): ...
    def _theme(self): return Theme.GOTHIC

# 3. Register it
from engine.prompt_builder import register_strategy
register_strategy(Theme.GOTHIC, GothicThemeStrategy)

# 4. Use it
result = transformer.transform(raw_text, theme=Theme.GOTHIC)
```

---

## Running the Full App (after Parts 2 & 3 are built)

```bash
streamlit run app/main.py
```

---

## Model Recommendations

| Model | Size | Quality | Speed |
|-------|------|---------|-------|
| `mistral` | ~4 GB | ★★★★☆ | Fast |
| `llama3` | ~4.7 GB | ★★★★★ | Medium |
| `phi3` | ~2.3 GB | ★★★☆☆ | Very Fast |
| `llama3:70b` | ~40 GB | ★★★★★ | Slow (needs 64GB RAM) |

Mistral is the recommended default — best balance of quality and speed
for the medieval transformation task.
