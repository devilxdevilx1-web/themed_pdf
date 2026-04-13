"""
app/main.py

SCRIPTORIUM — Themed PDF Generator
Streamlit UI entry-point.

Run with:
    streamlit run app/main.py

Design philosophy:
  - Rich medieval manuscript aesthetic injected via custom CSS
  - Three-column layout: sidebar | main editor | live preview
  - All state managed through st.session_state (no globals)
  - Controller is cached so the Ollama client is reused across reruns
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# ── Make sibling packages importable when launched as `streamlit run app/main.py`
ROOT = Path(__file__).parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from app.config import UI, THEMES, DEFAULT_THEME, enabled_themes, get_theme, all_config_as_dict
from app.controller import Controller, PipelineResult
from app.utils import (
    st_init, st_get, st_set,
    word_count, char_count, ms_to_human,
    format_file_info, dependency_warnings, get_system_info,
    truncate_preview,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s — %(message)s")
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Page Config (MUST be first Streamlit call)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title=UI.page_title,
    page_icon=UI.page_icon,
    layout=UI.layout,
    initial_sidebar_state=UI.sidebar_state,
)


# ---------------------------------------------------------------------------
# Session State Defaults
# ---------------------------------------------------------------------------
st_init({
    "pipeline_result": None,
    "input_text": "",
    "selected_theme": DEFAULT_THEME,
    "selected_model": "",
    "is_processing": False,
    "status_messages": [],
    "last_error": None,
    "show_raw_output": False,
    "show_config_debug": False,
})


# ---------------------------------------------------------------------------
# Cached Controller
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def get_controller() -> Controller:
    return Controller()


# ---------------------------------------------------------------------------
# Custom CSS — Full Medieval Manuscript Aesthetic
# ---------------------------------------------------------------------------

CUSTOM_CSS = """
<style>
/* ── Google Fonts ── */
@import url('https://fonts.googleapis.com/css2?family=IM+Fell+English:ital@0;1&family=Cinzel+Decorative:wght@400;700&family=Libre+Baskerville:ital,wght@0,400;0,700;1,400&display=swap');

/* ── CSS Variables ── */
:root {
    --parchment:        #f5e6c8;
    --parchment-dark:   #e8d5a3;
    --ink:              #2c1810;
    --ink-faded:        #5a3e2b;
    --crimson:          #8B1A1A;
    --gold:             #c8962a;
    --gold-light:       #e8b84b;
    --border-dark:      #6b3a2a;
    --sidebar-bg:       #1a0f08;
    --sidebar-text:     #d4b896;
    --font-body:        'IM Fell English', Georgia, serif;
    --font-display:     'Cinzel Decorative', serif;
    --font-readable:    'Libre Baskerville', Georgia, serif;
    --shadow-warm:      0 4px 24px rgba(44,24,16,0.25);
    --radius:           4px;
}

/* ── Global Reset ── */
html, body, [class*="css"] {
    font-family: var(--font-readable) !important;
    color: var(--ink);
}

/* ── App Background ── */
.stApp {
    background-color: #2a1a0e;
    background-image:
        radial-gradient(ellipse at 20% 20%, rgba(139,26,26,0.08) 0%, transparent 60%),
        radial-gradient(ellipse at 80% 80%, rgba(200,150,42,0.06) 0%, transparent 60%),
        url("data:image/svg+xml,%3Csvg width='60' height='60' viewBox='0 0 60 60' xmlns='http://www.w3.org/2000/svg'%3E%3Cg fill='none' fill-rule='evenodd'%3E%3Cg fill='%23c8962a' fill-opacity='0.03'%3E%3Cpath d='M36 34v-4h-2v4h-4v2h4v4h2v-4h4v-2h-4zm0-30V0h-2v4h-4v2h4v4h2V6h4V4h-4zM6 34v-4H4v4H0v2h4v4h2v-4h4v-2H6zM6 4V0H4v4H0v2h4v4h2V6h4V4H6z'/%3E%3C/g%3E%3C/g%3E%3C/svg%3E");
}

/* ── Main Content Area ── */
.block-container {
    padding: 2rem 2.5rem !important;
    max-width: 1400px !important;
}

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background: var(--sidebar-bg) !important;
    border-right: 2px solid var(--gold) !important;
}
[data-testid="stSidebar"] * {
    color: var(--sidebar-text) !important;
}
[data-testid="stSidebar"] .stMarkdown h1,
[data-testid="stSidebar"] .stMarkdown h2,
[data-testid="stSidebar"] .stMarkdown h3 {
    font-family: var(--font-display) !important;
    color: var(--gold-light) !important;
}
[data-testid="stSidebar"] hr {
    border-color: var(--gold) !important;
    opacity: 0.3;
}

/* ── Cards / Panels ── */
.manuscript-card {
    background: var(--parchment);
    border: 2px solid var(--border-dark);
    border-radius: var(--radius);
    padding: 2rem 2.5rem;
    box-shadow: var(--shadow-warm), inset 0 0 80px rgba(200,150,42,0.04);
    position: relative;
}
.manuscript-card::before {
    content: '';
    position: absolute;
    inset: 6px;
    border: 1px solid rgba(107,58,42,0.25);
    pointer-events: none;
}

/* ── App Title ── */
.app-masthead {
    text-align: center;
    padding: 1.5rem 0 0.5rem;
    border-bottom: 3px double var(--gold);
    margin-bottom: 2rem;
}
.app-masthead h1 {
    font-family: var(--font-display) !important;
    font-size: 2.6rem !important;
    color: var(--gold-light) !important;
    letter-spacing: 0.08em;
    text-shadow: 0 2px 8px rgba(0,0,0,0.6);
    margin: 0 !important;
}
.app-masthead .subtitle {
    font-family: var(--font-body);
    color: var(--sidebar-text);
    font-style: italic;
    font-size: 1rem;
    margin-top: 0.4rem;
    letter-spacing: 0.04em;
}
.app-masthead .glyphs {
    color: var(--gold);
    font-size: 1.2rem;
    letter-spacing: 0.6em;
    margin: 0.5rem 0;
}

/* ── Section Headers ── */
.section-header {
    font-family: var(--font-display) !important;
    font-size: 0.9rem !important;
    letter-spacing: 0.15em;
    text-transform: uppercase;
    color: var(--crimson) !important;
    border-bottom: 1px solid var(--border-dark);
    padding-bottom: 0.4rem;
    margin-bottom: 1rem !important;
}

/* ── Text Area ── */
textarea {
    font-family: var(--font-readable) !important;
    font-size: 0.97rem !important;
    background: #fffdf5 !important;
    border: 1px solid var(--parchment-dark) !important;
    border-radius: var(--radius) !important;
    color: var(--ink) !important;
    line-height: 1.7 !important;
}
textarea:focus {
    border-color: var(--gold) !important;
    box-shadow: 0 0 0 2px rgba(200,150,42,0.2) !important;
}

/* ── Buttons ── */
.stButton > button {
    font-family: var(--font-display) !important;
    font-size: 0.85rem !important;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    border-radius: var(--radius) !important;
    transition: all 0.2s ease !important;
}
/* Primary / Generate button */
.generate-btn > button {
    background: linear-gradient(135deg, #8B1A1A, #6b1414) !important;
    color: #f5e6c8 !important;
    border: 1px solid var(--gold) !important;
    padding: 0.75rem 2rem !important;
    width: 100% !important;
    font-size: 1rem !important;
    box-shadow: 0 4px 16px rgba(139,26,26,0.4) !important;
}
.generate-btn > button:hover {
    background: linear-gradient(135deg, #a02020, #8B1A1A) !important;
    box-shadow: 0 6px 24px rgba(139,26,26,0.6) !important;
    transform: translateY(-1px) !important;
}
.generate-btn > button:active {
    transform: translateY(0) !important;
}
/* Download button */
[data-testid="stDownloadButton"] > button {
    background: linear-gradient(135deg, #2c4a1e, #1f3516) !important;
    color: #d4e8c8 !important;
    border: 1px solid #5a8a42 !important;
    width: 100% !important;
}
[data-testid="stDownloadButton"] > button:hover {
    background: linear-gradient(135deg, #3a5e28, #2c4a1e) !important;
}

/* ── Selectbox / Dropdowns ── */
[data-baseweb="select"] > div {
    background: #fffdf5 !important;
    border-color: var(--parchment-dark) !important;
    font-family: var(--font-readable) !important;
}

/* ── Preview iframe container ── */
.preview-wrapper {
    border: 2px solid var(--border-dark);
    border-radius: var(--radius);
    overflow: hidden;
    box-shadow: var(--shadow-warm);
}
.preview-wrapper iframe {
    display: block;
    width: 100%;
    border: none;
}

/* ── Status / Info boxes ── */
.status-box {
    background: rgba(200,150,42,0.08);
    border-left: 3px solid var(--gold);
    border-radius: 0 var(--radius) var(--radius) 0;
    padding: 0.6rem 1rem;
    font-size: 0.9rem;
    color: var(--parchment);
    font-style: italic;
    margin: 0.4rem 0;
}
.error-box {
    background: rgba(139,26,26,0.12);
    border-left: 3px solid var(--crimson);
    border-radius: 0 var(--radius) var(--radius) 0;
    padding: 0.8rem 1rem;
    color: #f5c6c6;
    font-size: 0.9rem;
}
.success-box {
    background: rgba(42,90,30,0.15);
    border-left: 3px solid #5a8a42;
    border-radius: 0 var(--radius) var(--radius) 0;
    padding: 0.8rem 1rem;
    color: #c8e8b4;
    font-size: 0.9rem;
}

/* ── Metrics ── */
[data-testid="stMetric"] {
    background: rgba(245,230,200,0.06) !important;
    border: 1px solid rgba(200,150,42,0.2) !important;
    border-radius: var(--radius) !important;
    padding: 0.8rem 1rem !important;
}
[data-testid="stMetricLabel"] {
    color: var(--sidebar-text) !important;
    font-family: var(--font-display) !important;
    font-size: 0.7rem !important;
    letter-spacing: 0.1em !important;
    text-transform: uppercase !important;
}
[data-testid="stMetricValue"] {
    color: var(--gold-light) !important;
    font-family: var(--font-display) !important;
    font-size: 1.4rem !important;
}

/* ── Expanders ── */
[data-testid="stExpander"] {
    border: 1px solid rgba(107,58,42,0.3) !important;
    border-radius: var(--radius) !important;
    background: rgba(245,230,200,0.04) !important;
}
[data-testid="stExpander"] summary {
    font-family: var(--font-display) !important;
    font-size: 0.8rem !important;
    letter-spacing: 0.08em !important;
    text-transform: uppercase !important;
    color: var(--gold-light) !important;
}

/* ── Spinner ── */
.stSpinner > div {
    border-top-color: var(--gold) !important;
}

/* ── Dividers ── */
hr {
    border-color: rgba(200,150,42,0.2) !important;
}

/* ── Scrollbar ── */
::-webkit-scrollbar { width: 8px; height: 8px; }
::-webkit-scrollbar-track { background: #1a0f08; }
::-webkit-scrollbar-thumb { background: var(--border-dark); border-radius: 4px; }
::-webkit-scrollbar-thumb:hover { background: var(--gold); }

/* ── Responsive adjustments ── */
@media (max-width: 900px) {
    .app-masthead h1 { font-size: 1.8rem !important; }
}
</style>
"""


# ---------------------------------------------------------------------------
# Component Renderers
# ---------------------------------------------------------------------------

def render_masthead():
    st.markdown("""
    <div class="app-masthead">
        <p class="glyphs">⚔ ✦ ✦ ✦ ⚔</p>
        <h1>SCRIPTORIUM</h1>
        <p class="subtitle">
            An illuminated manuscript generator &mdash;
            powered by local AI &amp; ancient aesthetics
        </p>
        <p class="glyphs">⚔ ✦ ✦ ✦ ⚔</p>
    </div>
    """, unsafe_allow_html=True)


def render_sidebar(controller: Controller):
    with st.sidebar:
        st.markdown("### ⚔ Scriptorium")
        st.markdown("*The Offline Manuscript Engine*")
        st.markdown("---")

        # --- Ollama Health ---
        st.markdown("**🔮 Ollama Status**")
        with st.spinner("Checking…"):
            healthy, health_msg = controller.check_ollama_health()

        if healthy:
            st.markdown(
                f'<div class="success-box">✅ {health_msg}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f'<div class="error-box">❌ {health_msg}</div>',
                unsafe_allow_html=True,
            )

        st.markdown("---")

        # --- Model Selector ---
        st.markdown("**🧠 Model**")
        models = controller.get_available_models()
        if models:
            current_model = st_get("selected_model") or models[0]
            selected = st.selectbox(
                "Local model",
                options=models,
                index=models.index(current_model) if current_model in models else 0,
                label_visibility="collapsed",
            )
            st_set("selected_model", selected)
        else:
            st.markdown(
                '<div class="error-box">No models found.<br>'
                'Run: <code>ollama pull mistral</code></div>',
                unsafe_allow_html=True,
            )

        st.markdown("---")

        # --- System Warnings ---
        warnings = controller.system_warnings()
        if warnings:
            st.markdown("**⚠️ System Warnings**")
            for w in warnings:
                st.warning(w)
            st.markdown("---")

        # --- Theme Info ---
        selected_theme_id = st_get("selected_theme", DEFAULT_THEME)
        try:
            theme_meta = get_theme(selected_theme_id)
            st.markdown(f"**🎨 Active Theme**")
            st.markdown(f"*{theme_meta.label}*")
            st.markdown(f"<small>{theme_meta.description}</small>", unsafe_allow_html=True)
        except KeyError:
            pass

        st.markdown("---")

        # --- Debug Panel ---
        if UI.show_debug_panel:
            with st.expander("🔧 Config Debug"):
                st.json(all_config_as_dict())

        # --- Links ---
        st.markdown("""
        <small style="opacity:0.5;">
        Runs 100% offline via Ollama.<br>
        No data leaves your machine.
        </small>
        """, unsafe_allow_html=True)


def render_theme_selector() -> str:
    st.markdown('<p class="section-header">I. Choose Thy Theme</p>', unsafe_allow_html=True)

    themes = enabled_themes()
    all_themes_list = list(THEMES.values())

    cols = st.columns(len(all_themes_list))
    current = st_get("selected_theme", DEFAULT_THEME)

    for i, theme in enumerate(all_themes_list):
        with cols[i]:
            if theme.coming_soon:
                st.markdown(
                    f"""
                    <div style="
                        border:1px solid rgba(107,58,42,0.3);
                        border-radius:4px;
                        padding:1rem;
                        text-align:center;
                        opacity:0.4;
                        cursor:not-allowed;
                    ">
                        <div style="font-size:1.8rem">{theme.icon}</div>
                        <div style="font-size:0.75rem;font-family:'Cinzel Decorative',serif;
                                    letter-spacing:0.05em;color:#c8962a;margin-top:0.4rem">
                            {theme.label.split('  ')[1] if '  ' in theme.label else theme.label}
                        </div>
                        <div style="font-size:0.65rem;color:#888;margin-top:0.2rem">
                            Coming Soon
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                is_selected = current == theme.id
                border_color = "#c8962a" if is_selected else "rgba(107,58,42,0.3)"
                bg = "rgba(200,150,42,0.1)" if is_selected else "transparent"
                if st.button(
                    f"{theme.icon}  {theme.label.split('  ')[1] if '  ' in theme.label else theme.label}",
                    key=f"theme_btn_{theme.id}",
                    use_container_width=True,
                ):
                    st_set("selected_theme", theme.id)
                    st.rerun()

    return st_get("selected_theme", DEFAULT_THEME)


def render_text_input() -> str:
    st.markdown('<p class="section-header">II. Enter Thy Text</p>', unsafe_allow_html=True)

    placeholder = (
        "Paste or type your text here. It shall be transformed into an illuminated "
        "manuscript by the AI scribe...\n\n"
        "Example: The team meeting has been cancelled due to the storm. "
        "We will reschedule once the weather clears. Please check your email for updates."
    )

    text = st.text_area(
        "Source Text",
        value=st_get("input_text", ""),
        height=260,
        placeholder=placeholder,
        label_visibility="collapsed",
        key="text_area_input",
    )
    st_set("input_text", text)

    # Word / char counter
    wc = word_count(text)
    cc = char_count(text)
    from app.config import TRANSFORMER
    pct = min(100, int(cc / TRANSFORMER.max_input_chars * 100))
    counter_color = "#e8b84b" if pct < 80 else "#e87b42" if pct < 95 else "#e84242"

    st.markdown(
        f'<div style="text-align:right;font-size:0.78rem;color:{counter_color};'
        f'font-family:\'Libre Baskerville\',serif;margin-top:0.25rem;">'
        f'{wc:,} words  •  {cc:,} / 8,000 chars'
        f'</div>',
        unsafe_allow_html=True,
    )

    return text


def render_generate_button(text: str, theme_id: str, controller: Controller):
    st.markdown('<p class="section-header">III. Invoke the Scribe</p>', unsafe_allow_html=True)

    ready = bool(text.strip()) and len(text.strip()) >= 20
    disabled = not ready or st_get("is_processing", False)

    st.markdown('<div class="generate-btn">', unsafe_allow_html=True)
    clicked = st.button(
        "⚔  Transform into Manuscript",
        disabled=disabled,
        use_container_width=True,
        key="generate_btn",
    )
    st.markdown('</div>', unsafe_allow_html=True)

    if not ready:
        st.markdown(
            '<div class="status-box">Enter at least 20 characters to invoke the scribe.</div>',
            unsafe_allow_html=True,
        )

    if clicked and ready:
        _run_pipeline(text, theme_id, controller)


def _run_pipeline(text: str, theme_id: str, controller: Controller):
    """Execute pipeline with live status updates."""
    st_set("is_processing", True)
    st_set("last_error", None)
    st_set("pipeline_result", None)

    status_container = st.empty()
    progress_bar = st.progress(0, text="Preparing the scriptorium…")

    steps = [
        (0.1,  "🤖  Invoking the AI scribe…"),
        (0.45, "✦   Applying decorative flourishes…"),
        (0.70, "📜  Illuminating the manuscript…"),
        (0.90, "🖨   Pressing the parchment…"),
        (1.0,  "✅  Complete"),
    ]
    step_idx = [0]

    def on_status(msg: str):
        idx = step_idx[0]
        if idx < len(steps):
            pct, label = steps[idx]
            progress_bar.progress(pct, text=label)
            step_idx[0] += 1
        status_container.markdown(
            f'<div class="status-box">{msg}</div>', unsafe_allow_html=True
        )

    try:
        result: PipelineResult = controller.run_pipeline(
            raw_text=text,
            theme_id=theme_id,
            on_status=on_status,
        )
        st_set("pipeline_result", result)

        if result.success:
            progress_bar.progress(1.0, text="✅  Manuscript complete!")
            status_container.empty()
        else:
            progress_bar.empty()
            status_container.empty()
            st_set("last_error", result.error)

    except Exception as exc:
        logger.exception("Unexpected pipeline error")
        st_set("last_error", f"Unexpected error: {exc}")
        progress_bar.empty()
        status_container.empty()

    finally:
        st_set("is_processing", False)

    st.rerun()


def render_results(result: PipelineResult):
    """Render the full results section: metrics, preview, download."""
    st.markdown("---")
    st.markdown('<p class="section-header">IV. The Illuminated Manuscript</p>', unsafe_allow_html=True)

    # --- Metrics row ---
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Words", f"{result.word_count:,}")
    c2.metric("Ornate Phrases", str(result.ornate_count))
    c3.metric("Model", result.model_used.split(":")[0] if result.model_used else "—")
    c4.metric("Time", ms_to_human(result.total_ms))

    # --- Warnings ---
    if result.warnings:
        for w in result.warnings:
            st.warning(w)

    # --- Title ---
    if result.transformed_title:
        st.markdown(
            f"""
            <div style="
                text-align:center;
                font-family:'Cinzel Decorative',serif;
                font-size:1.3rem;
                color:#e8b84b;
                letter-spacing:0.06em;
                margin: 1rem 0 1.5rem;
                padding: 0.8rem;
                border-top: 1px solid rgba(200,150,42,0.3);
                border-bottom: 1px solid rgba(200,150,42,0.3);
            ">
                {result.transformed_title}
            </div>
            """,
            unsafe_allow_html=True,
        )

    # --- Preview + Download side by side ---
    preview_col, action_col = st.columns([3, 1])

    with preview_col:
        st.markdown("**📜 Preview**")
        if result.html_preview:
            # Embed the rendered HTML in an iframe
            import base64
            encoded = base64.b64encode(result.html_preview.encode("utf-8")).decode()
            iframe_html = f"""
            <div class="preview-wrapper">
                <iframe
                    src="data:text/html;base64,{encoded}"
                    height="{UI.preview_height_px}"
                    style="width:100%;border:none;"
                    title="Manuscript Preview">
                </iframe>
            </div>
            """
            st.markdown(iframe_html, unsafe_allow_html=True)
        else:
            st.info("No preview available.")

    with action_col:
        st.markdown("**⬇ Download**")

        if result.pdf_bytes:
            st.download_button(
                label="📄  Download PDF",
                data=result.pdf_bytes,
                file_name="manuscript.pdf",
                mime="application/pdf",
                use_container_width=True,
            )
            st.markdown(
                f'<div style="font-size:0.72rem;color:#888;margin-top:0.4rem;text-align:center;">'
                f'{len(result.pdf_bytes) // 1024} KB</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div class="error-box">PDF not generated.<br>'
                'Check WeasyPrint / pdfkit installation.</div>',
                unsafe_allow_html=True,
            )

        st.markdown("---")

        # HTML download fallback
        if result.html_preview:
            st.download_button(
                label="🌐  Download HTML",
                data=result.html_preview.encode("utf-8"),
                file_name="manuscript.html",
                mime="text/html",
                use_container_width=True,
            )

        st.markdown("---")

        # Timing breakdown
        if UI.show_timing and result.step_timings:
            with st.expander("⏱ Timing"):
                for step, ms in result.step_timings.items():
                    st.markdown(
                        f'<div style="font-size:0.78rem;color:#888;">'
                        f'{step}: <b style="color:#e8b84b">{ms_to_human(ms)}</b>'
                        f'</div>',
                        unsafe_allow_html=True,
                    )

    # --- Raw LLM output ---
    with st.expander("🔍  Raw AI Output"):
        if result.html_preview:
            st.text_area(
                "Raw LLM output",
                value=truncate_preview(
                    # Extract from pipeline result stored in session
                    st_get("pipeline_result").html_preview or "—",
                    max_chars=3000,
                ),
                height=200,
                label_visibility="collapsed",
            )


def render_empty_state():
    """Placeholder shown before first generation."""
    st.markdown(
        """
        <div style="
            text-align:center;
            padding: 4rem 2rem;
            opacity: 0.5;
        ">
            <div style="font-size:3rem;">⚔</div>
            <div style="
                font-family:'Cinzel Decorative',serif;
                font-size:1rem;
                color:#c8962a;
                letter-spacing:0.12em;
                margin-top:1rem;
            ">
                AWAITING THE SCRIBE
            </div>
            <div style="
                font-family:'IM Fell English',serif;
                font-style:italic;
                font-size:0.9rem;
                color:#8a7060;
                margin-top:0.8rem;
                max-width:320px;
                margin-left:auto;
                margin-right:auto;
            ">
                Enter thy text and invoke the transformation<br>to reveal the illuminated manuscript.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_error(error_msg: str):
    st.markdown(
        f'<div class="error-box">⚠️  <strong>Error:</strong><br>{error_msg}</div>',
        unsafe_allow_html=True,
    )
    st.markdown("")
    with st.expander("🔧 Troubleshooting"):
        st.markdown("""
        **Common fixes:**

        1. **Ollama not running** → Open a terminal and run `ollama serve`
        2. **No model pulled** → Run `ollama pull mistral`
        3. **PDF generation failed** → Install WeasyPrint: `pip install weasyprint`
        4. **Input too short** → Enter at least 20 characters
        5. **Timeout** → Try a shorter input text or a faster model
        """)


# ---------------------------------------------------------------------------
# Main Layout
# ---------------------------------------------------------------------------

def main():
    # Inject CSS
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    # Controller (cached singleton)
    controller = get_controller()

    # Sidebar
    render_sidebar(controller)

    # Masthead
    render_masthead()

    # --- Two-column layout: left = inputs, right = results ---
    left_col, right_col = st.columns([1, 1], gap="large")

    with left_col:
        # Theme selector
        theme_id = render_theme_selector()
        st.markdown("")

        # Text input
        input_text = render_text_input()
        st.markdown("")

        # Generate button
        render_generate_button(input_text, theme_id, controller)

        # Error display
        last_error = st_get("last_error")
        if last_error:
            st.markdown("")
            render_error(last_error)

    with right_col:
        result: PipelineResult | None = st_get("pipeline_result")

        if st_get("is_processing"):
            # Placeholder while processing runs (actual progress is in left col)
            st.markdown(
                '<div style="text-align:center;padding:3rem;opacity:0.6;">'
                '<div style="font-size:2rem">📜</div>'
                '<div style="font-family:\'Cinzel Decorative\',serif;'
                'color:#c8962a;font-size:0.85rem;margin-top:1rem;letter-spacing:0.1em;">'
                'THE SCRIBE IS AT WORK…</div>'
                '</div>',
                unsafe_allow_html=True,
            )
        elif result and result.success:
            render_results(result)
        elif result and not result.success:
            # Error already shown in left column; show placeholder here
            render_empty_state()
        else:
            render_empty_state()

    # --- Footer ---
    st.markdown("---")
    st.markdown(
        """
        <div style="
            text-align:center;
            font-size:0.72rem;
            color:#4a3020;
            font-family:'IM Fell English',serif;
            font-style:italic;
            padding:0.5rem 0 1rem;
        ">
            SCRIPTORIUM &nbsp;⚔&nbsp; Runs entirely offline &nbsp;⚔&nbsp;
            Powered by Ollama &amp; local LLMs &nbsp;⚔&nbsp; No data leaves thy machine
        </div>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()