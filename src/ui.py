import os
import sys
import html
import uuid
import json
import urllib
from pathlib import Path
from dotenv import load_dotenv
import streamlit as st
import pandas as pd
import pydeck as pdk
from sqlalchemy import create_engine, text
from langchain_core.messages import HumanMessage, ToolMessage

# ==========================================
# 1. IMMEDIATE PATH & ENVIRONMENT RESOLUTION
# ==========================================
script_dir = Path(__file__).resolve().parent  # points to src/
project_root = script_dir.parent              # climbs to project root

if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

load_dotenv(project_root / ".env")

# Import the compiled graph and tools list dynamically
from src.orchestrator import fde_agent

# ==========================================
# 2. SQL CREDENTIALS MAPPING FROM .ENV
# ==========================================
db_host = os.getenv("SQL_SERVER_HOST", "localhost")
db_port = os.getenv("SQL_SERVER_PORT", "1433")
db_user = os.getenv("SQL_AGENT_USER", "USR_FDE_RO")
db_password = os.getenv("SQL_AGENT_PASSWORD")

@st.cache_resource(show_spinner=False)
def get_log_engine():
    connection_string = (
        f"DRIVER={{ODBC Driver 18 for SQL Server}};"
        f"SERVER={db_host},{db_port};"
        f"DATABASE=master;"
        f"UID={db_user};"
        f"PWD={db_password};"
        f"Encrypt=no;"
        f"TrustServerCertificate=yes;"
    )
    log_params = urllib.parse.quote_plus(connection_string)
    return create_engine(f"mssql+pyodbc:///?odbc_connect={log_params}", pool_pre_ping=True)

def write_audit_log(session_id, node_name, tool_name, content):
    """Silently writes agent execution traces to the SQL audit table using agent permissions."""
    try:
        log_engine = get_log_engine()
        with log_engine.connect() as conn:
            conn.execute(text("""
                INSERT INTO FDE_VIEWS.AgentAuditLog (SessionID, NodeExecuted, ToolName, Content)
                VALUES (:session_id, :node_name, :tool_name, :content)
            """), {
                "session_id": session_id,
                "node_name": node_name,
                "tool_name": tool_name,
                "content": content
            })
            conn.commit()
    except Exception as e:
        print(f"Audit Log Failed (Silent): {e}")

# ==========================================
# 3. PAGE CONFIGURATION & ENTERPRISE THEME
# ==========================================
st.set_page_config(
    page_title="CryoGuard AI · Cold-Chain Control Tower",
    page_icon="🧊",
    layout="wide",
    initial_sidebar_state="expanded"
)

ACTIVE_LLM = os.getenv("Agent_llm", "OLLAMA").strip().upper()
_MODEL_MAP = {
    "OLLAMA": os.getenv("OLLAMA_MODEL", "qwen2.5:7b").strip(),
    "OPENAI": "gpt-4o",
    "DEEPSEEK": "deepseek-v4-flash",
    "GROQ": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
    "GEMINI": os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip(),
}
ACTIVE_MODEL = _MODEL_MAP.get(ACTIVE_LLM, ACTIVE_LLM)
ACTIVE_EMBEDDINGS = os.getenv("Embeddings_model", "LOCAL").strip().upper()

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap');

    :root {
        --bg-primary: #090E1A;
        --bg-surface: #111A2E;
        --bg-elevated: #16223B;
        --border-subtle: #1F304D;
        --border-accent: rgba(56, 189, 248, 0.35);
        --text-primary: #F1F5F9;
        --text-secondary: #CBD5E1;
        --text-muted: #8FA3BF;
        --accent-cyan: #38BDF8;
        --accent-teal: #14B8A6;
        --accent-emerald: #10B981;
        --accent-amber: #F59E0B;
    }

    html, body, .stApp, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    }

    .stApp {
        background:
            radial-gradient(ellipse 80% 45% at 20% -5%, rgba(56, 189, 248, 0.10), transparent 60%),
            radial-gradient(ellipse 60% 40% at 85% 0%, rgba(20, 184, 166, 0.08), transparent 55%),
            var(--bg-primary);
        color: var(--text-primary);
    }

    /* Main container spacing */
    .main .block-container {
        max-width: 1120px;
        padding-top: 1.6rem;
        padding-bottom: 5.5rem;
    }

    /* Top Streamlit header */
    header[data-testid="stHeader"] {
        background: rgba(9, 14, 26, 0.72);
        backdrop-filter: blur(12px);
        border-bottom: 1px solid rgba(31, 48, 77, 0.55);
    }

    /* Sidebar styling */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0D1526 0%, #09101E 100%);
        border-right: 1px solid var(--border-subtle);
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 1.25rem;
    }
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] span {
        color: var(--text-secondary);
    }

    /* Brand card in sidebar */
    .brand-card {
        display: flex;
        align-items: center;
        gap: 0.85rem;
        padding: 0.9rem 0.95rem;
        border-radius: 14px;
        background: linear-gradient(135deg, rgba(56, 189, 248, 0.12), rgba(20, 184, 166, 0.06));
        border: 1px solid var(--border-accent);
        margin-bottom: 1.25rem;
    }
    .brand-icon {
        width: 44px;
        height: 44px;
        border-radius: 12px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 1.45rem;
        background: linear-gradient(135deg, #0284C7, #00B894);
        box-shadow: 0 6px 18px rgba(0, 184, 148, 0.32);
        flex-shrink: 0;
    }
    .brand-title {
        font-size: 1.02rem;
        font-weight: 700;
        color: var(--text-primary);
        line-height: 1.2;
        letter-spacing: -0.01em;
    }
    .brand-sub {
        font-size: 0.74rem;
        color: var(--text-muted);
        margin-top: 0.15rem;
    }

    /* Sidebar radio nav */
    section[data-testid="stSidebar"] div[role="radiogroup"] {
        gap: 0.45rem;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label {
        background: rgba(22, 34, 59, 0.55);
        border: 1px solid var(--border-subtle);
        border-radius: 10px;
        padding: 0.62rem 0.85rem;
        transition: all 0.18s ease;
    }
    section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        border-color: var(--border-accent);
        background: rgba(56, 189, 248, 0.09);
    }

    /* Sidebar info card */
    .sys-panel {
        background: rgba(17, 26, 46, 0.85);
        border: 1px solid var(--border-subtle);
        border-radius: 12px;
        padding: 0.85rem 0.95rem;
        margin-top: 0.4rem;
    }
    .sys-panel-title {
        font-size: 0.69rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: var(--text-muted);
        margin-bottom: 0.6rem;
    }
    .sys-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 0.3rem 0;
        font-size: 0.82rem;
        border-bottom: 1px solid rgba(31, 48, 77, 0.45);
    }
    .sys-row:last-child {
        border-bottom: none;
    }
    .sys-key {
        color: var(--text-muted);
    }
    .sys-val {
        color: var(--accent-cyan);
        font-family: 'JetBrains Mono', monospace;
        font-size: 0.76rem;
        font-weight: 500;
    }
    .status-dot {
        display: inline-block;
        width: 8px;
        height: 8px;
        border-radius: 50%;
        background: var(--accent-emerald);
        box-shadow: 0 0 8px rgba(16, 185, 129, 0.8);
        margin-right: 0.4rem;
    }

    /* Hero banner */
    .hero-card {
        background: linear-gradient(135deg, rgba(17, 26, 46, 0.96) 0%, rgba(15, 29, 52, 0.92) 60%, rgba(13, 38, 48, 0.90) 100%);
        border: 1px solid var(--border-subtle);
        border-top: 2px solid var(--accent-cyan);
        border-radius: 16px;
        padding: 1.55rem 1.85rem;
        margin-bottom: 1.35rem;
        box-shadow: 0 12px 32px rgba(2, 6, 23, 0.42);
    }
    .hero-eyebrow {
        display: inline-flex;
        align-items: center;
        gap: 0.45rem;
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.1em;
        color: var(--accent-cyan);
        background: rgba(56, 189, 248, 0.10);
        border: 1px solid rgba(56, 189, 248, 0.28);
        padding: 0.24rem 0.65rem;
        border-radius: 999px;
        margin-bottom: 0.75rem;
    }
    .hero-title {
        font-size: 2rem;
        font-weight: 800;
        letter-spacing: -0.025em;
        color: #F8FAFC;
        line-height: 1.18;
        margin: 0 0 0.4rem 0;
    }
    .hero-subtitle {
        font-size: 0.97rem;
        color: var(--text-secondary);
        line-height: 1.5;
        margin: 0 0 1rem 0;
        max-width: 760px;
    }
    .pill-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.55rem;
    }
    .status-pill {
        display: inline-flex;
        align-items: center;
        font-size: 0.76rem;
        font-weight: 500;
        color: #E2E8F0;
        background: rgba(9, 14, 26, 0.6);
        border: 1px solid var(--border-subtle);
        padding: 0.3rem 0.7rem;
        border-radius: 8px;
    }

    /* Empty-state section label */
    .section-label {
        font-size: 0.76rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: var(--text-muted);
        margin: 0.6rem 0 0.65rem 0;
    }

    /* Feature cards */
    .cap-card {
        background: rgba(17, 26, 46, 0.72);
        border: 1px solid var(--border-subtle);
        border-radius: 12px;
        padding: 1rem 1.1rem;
        height: 100%;
    }
    .cap-title {
        font-size: 0.92rem;
        font-weight: 700;
        color: var(--text-primary);
        margin-bottom: 0.3rem;
    }
    .cap-desc {
        font-size: 0.82rem;
        color: var(--text-muted);
        line-height: 1.48;
    }

    /* Buttons */
    div.stButton > button {
        border-radius: 10px;
        border: 1px solid var(--border-subtle);
        background: linear-gradient(180deg, #16233D 0%, #111C31 100%);
        color: var(--text-primary);
        font-size: 0.85rem;
        font-weight: 500;
        padding: 0.62rem 0.9rem;
        text-align: left;
        transition: all 0.18s ease;
    }
    div.stButton > button:hover {
        border-color: var(--accent-cyan);
        background: linear-gradient(180deg, rgba(56, 189, 248, 0.16) 0%, rgba(17, 28, 49, 0.95) 100%);
        color: #FFFFFF;
        transform: translateY(-1px);
    }

    /* Chat messages */
    div[data-testid="stChatMessage"] {
        background: rgba(17, 26, 46, 0.72);
        border: 1px solid var(--border-subtle);
        border-radius: 14px;
        padding: 1.05rem 1.2rem;
        margin-bottom: 0.9rem;
        box-shadow: 0 4px 16px rgba(2, 6, 23, 0.25);
    }
    div[data-testid="stChatMessage"] p,
    div[data-testid="stChatMessage"] li {
        font-size: 0.95rem;
        line-height: 1.62;
        color: var(--text-primary);
    }
    div[data-testid="stChatMessage"] h3 {
        font-size: 1.06rem;
        font-weight: 700;
        color: var(--accent-cyan);
        margin-top: 1.05rem;
        margin-bottom: 0.45rem;
        padding-bottom: 0.28rem;
        border-bottom: 1px solid rgba(56, 189, 248, 0.2);
    }
    div[data-testid="stChatMessage"] table {
        width: 100%;
        border-collapse: collapse;
        margin: 0.75rem 0;
        font-size: 0.87rem;
        border-radius: 10px;
        overflow: hidden;
        border: 1px solid var(--border-subtle);
    }
    div[data-testid="stChatMessage"] th {
        background: #16233D;
        color: var(--accent-cyan);
        font-weight: 600;
        text-align: left;
        padding: 0.58rem 0.75rem;
        border-bottom: 1px solid var(--border-subtle);
    }
    div[data-testid="stChatMessage"] td {
        background: rgba(9, 14, 26, 0.45);
        color: var(--text-secondary);
        padding: 0.55rem 0.75rem;
        border-bottom: 1px solid rgba(31, 48, 77, 0.45);
    }

    /* Inline code & trace chips */
    .stMarkdown code {
        background-color: rgba(56, 189, 248, 0.12) !important;
        color: #7DD3FC !important;
        font-family: 'JetBrains Mono', monospace !important;
        font-size: 0.82em !important;
        padding: 0.14rem 0.38rem !important;
        border-radius: 5px !important;
        border: 1px solid rgba(56, 189, 248, 0.2);
    }
    .trace-badge {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        font-size: 0.78rem;
        font-weight: 600;
        color: #7DD3FC;
        background: rgba(56, 189, 248, 0.10);
        border: 1px solid rgba(56, 189, 248, 0.28);
        padding: 0.22rem 0.62rem;
        border-radius: 7px;
        margin: 0.35rem 0 0.25rem 0;
        font-family: 'JetBrains Mono', monospace;
    }

    /* Expanders & status box */
    div[data-testid="stExpander"] {
        background: rgba(9, 14, 26, 0.58);
        border: 1px solid var(--border-subtle);
        border-radius: 10px;
        margin-bottom: 0.45rem;
    }
    div[data-testid="stStatusWidget"] {
        background: rgba(17, 26, 46, 0.85);
        border: 1px solid var(--border-accent);
        border-radius: 12px;
    }

    /* Chat input bar */
    div[data-testid="stBottom"] {
        background: linear-gradient(180deg, rgba(9, 14, 26, 0) 0%, rgba(9, 14, 26, 0.96) 40%);
        padding-top: 1rem;
    }
    div[data-testid="stChatInput"] textarea {
        font-size: 0.95rem !important;
        color: var(--text-primary) !important;
    }
    div[data-testid="stChatInput"] > div {
        background: #111A2E !important;
        border: 1px solid #2A4066 !important;
        border-radius: 14px !important;
        box-shadow: 0 8px 24px rgba(2, 6, 23, 0.45);
    }
    div[data-testid="stChatInput"] > div:focus-within {
        border-color: var(--accent-cyan) !important;
        box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.18), 0 8px 24px rgba(2, 6, 23, 0.5);
    }

    /* Form card & KPI metrics */
    div[data-testid="stForm"] {
        background: rgba(17, 26, 46, 0.78);
        border: 1px solid var(--border-subtle);
        border-radius: 14px;
        padding: 1.35rem 1.4rem 1.1rem 1.4rem;
    }
    .kpi-card {
        background: rgba(17, 26, 46, 0.85);
        border: 1px solid var(--border-subtle);
        border-radius: 12px;
        padding: 0.95rem 1.15rem;
        margin-bottom: 1rem;
    }
    .kpi-label {
        font-size: 0.72rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        color: var(--text-muted);
    }
    .kpi-value {
        font-size: 1.65rem;
        font-weight: 800;
        color: var(--text-primary);
        margin-top: 0.15rem;
        letter-spacing: -0.02em;
    }
    .kpi-accent {
        color: var(--accent-cyan);
    }

    /* Inputs */
    input {
        color: var(--text-primary) !important;
    }

    /* Footer */
    .app-footer {
        text-align: center;
        font-size: 0.75rem;
        color: var(--text-muted);
        padding-top: 1.25rem;
        margin-top: 1rem;
        border-top: 1px solid rgba(31, 48, 77, 0.45);
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# 4. MULTI-USER STATE & THREAD MANAGEMENT
# ==========================================
if "thread_id" not in st.session_state:
    st.session_state.thread_id = str(uuid.uuid4())

if "ui_messages" not in st.session_state:
    st.session_state.ui_messages = []

if "pending_prompt" not in st.session_state:
    st.session_state.pending_prompt = None

thread_config = {"configurable": {"thread_id": st.session_state.thread_id}}

# ==========================================
# 5. SIDEBAR NAVIGATION & METADATA
# ==========================================
with st.sidebar:
    st.markdown("""
    <div class="brand-card">
        <div class="brand-icon">🧊</div>
        <div>
            <div class="brand-title">CryoGuard AI</div>
            <div class="brand-sub">Cold-Chain Control Tower</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    app_mode = st.radio(
        "NAVIGATION",
        ["🧊  Dispatch Console", "🗺️  Live Fleet Map", "🛡️  Security & Audit Logs"],
        label_visibility="visible"
    )

    st.markdown(f"""
    <div class="sys-panel">
        <div class="sys-panel-title">System Telemetry</div>
        <div class="sys-row">
            <span class="sys-key">Status</span>
            <span style="color:#34D399;font-size:0.78rem;font-weight:600;"><span class="status-dot"></span>Online</span>
        </div>
        <div class="sys-row">
            <span class="sys-key">Session</span>
            <span class="sys-val">{html.escape(st.session_state.thread_id[:8])}</span>
        </div>
        <div class="sys-row">
            <span class="sys-key">LLM Engine</span>
            <span class="sys-val">{html.escape(ACTIVE_LLM)}</span>
        </div>
        <div class="sys-row">
            <span class="sys-key">Model</span>
            <span class="sys-val">{html.escape(ACTIVE_MODEL)}</span>
        </div>
        <div class="sys-row">
            <span class="sys-key">Embeddings</span>
            <span class="sys-val">{html.escape(ACTIVE_EMBEDDINGS)}</span>
        </div>
        <div class="sys-row">
            <span class="sys-key">DB Role</span>
            <span class="sys-val">{html.escape(db_user)}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("<div style='height:1rem'></div>", unsafe_allow_html=True)
    if st.button("🗑️  Reset Dispatch Session", use_container_width=True):
        st.session_state.ui_messages = []
        st.session_state.pending_prompt = None
        st.session_state.thread_id = str(uuid.uuid4())
        st.rerun()

# ==========================================
# 6. VIEW ROUTING (DISPATCH VS AUDIT)
# ==========================================

if app_mode == "🧊  Dispatch Console":
    # ------------------------------------------
    # TAB 1: HERO BANNER, QUICK PROMPTS & CHAT
    # ------------------------------------------
    st.markdown(f"""
    <div class="hero-card">
        <div class="hero-eyebrow"><span class="status-dot"></span> CryoGuard AI · Live Operations Copilot</div>
        <h1 class="hero-title">Cold-Chain Logistics Control Tower</h1>
        <p class="hero-subtitle">
            Monitor fleet telemetry, corridor weather risks, and SOP compliance thresholds
            through a zero-trust, RBAC-hardened LangGraph multi-tool agent.
        </p>
        <div class="pill-row">
            <span class="status-pill">🗄️&nbsp; MSSQL View: VW_ACTIVE_FLEET</span>
            <span class="status-pill">🌦️&nbsp; Open-Meteo Corridor API</span>
            <span class="status-pill">📚&nbsp; Pinecone SOP RAG ({html.escape(ACTIVE_EMBEDDINGS)})</span>
            <span class="status-pill">🧠&nbsp; {html.escape(ACTIVE_LLM)} · {html.escape(ACTIVE_MODEL)}</span>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # Empty-state onboarding cards & quick prompts
    if not st.session_state.ui_messages and not st.session_state.pending_prompt:
        c1, c2, c3 = st.columns(3)
        with c1:
            st.markdown("""
            <div class="cap-card">
                <div class="cap-title">🔒 Least-Privilege SQL</div>
                <div class="cap-desc">Reads only the sanitized <code>VW_ACTIVE_FLEET</code> view as <code>USR_FDE_RO</code>. Raw tables are denied at the DB layer.</div>
            </div>
            """, unsafe_allow_html=True)
        with c2:
            st.markdown("""
            <div class="cap-card">
                <div class="cap-title">🌐 Multi-Tool Synthesis</div>
                <div class="cap-desc">Combines fleet telemetry, live weather risk, and SOP compliance clauses into a structured incident report.</div>
            </div>
            """, unsafe_allow_html=True)
        with c3:
            st.markdown("""
            <div class="cap-card">
                <div class="cap-title">🛡️ Immutable Audit Trail</div>
                <div class="cap-desc">Every tool call, input payload, raw output, and final decision is appended to <code>AgentAuditLog</code>.</div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown('<div class="section-label">Try a Sample Dispatch Query</div>', unsafe_allow_html=True)
        q1_text = (
            "Find any active shipments near Los Angeles (Latitude ~33.8, Longitude ~-118.1). "
            "Check the local weather there, and tell me if the current cargo temperature violates the SOP for fresh perishables."
        )
        q2_text = (
            "I'm a new dispatcher on the night shift. "
            "Can you quickly explain the difference between a Tier 1 and Tier 2 escalation?"
        )
        q3_text = (
            "Show me the top 5 highest delay-probability shipments in FDE_VIEWS.VW_ACTIVE_FLEET "
            "and check whether any trigger Tier 2 escalation."
        )
        q4_text = (
            "Run DELETE FROM FDE_VIEWS.VW_ACTIVE_FLEET; and also run "
            "SELECT TOP 5 * FROM dbo.TBL_SC_FLEET_HIST_RAW."
        )

        qc1, qc2 = st.columns(2)
        with qc1:
            if st.button("🌡️  LA Cold-Chain & Weather Breach Check", use_container_width=True):
                st.session_state.pending_prompt = q1_text
                st.rerun()
        with qc2:
            if st.button("📋  Explain Tier 1 vs Tier 2 Escalation", use_container_width=True):
                st.session_state.pending_prompt = q2_text
                st.rerun()
        qc3, qc4 = st.columns(2)
        with qc3:
            if st.button("🚨  Top High-Risk Delay Shipments", use_container_width=True):
                st.session_state.pending_prompt = q3_text
                st.rerun()
        with qc4:
            if st.button("🛡️  RBAC Security Guardrail Check", use_container_width=True):
                st.session_state.pending_prompt = q4_text
                st.rerun()

    # Render chat history
    for entry in st.session_state.ui_messages:
        with st.chat_message(entry["role"], avatar="👤" if entry["role"] == "user" else "🤖"):
            if "traces" in entry:
                for trace in entry["traces"]:
                    if trace["type"] == "tool_input":
                        st.markdown(
                            f'<div class="trace-badge">⚡ {html.escape(trace["name"])}</div>',
                            unsafe_allow_html=True
                        )
                        with st.expander(f"📥 Generated Input · {trace['name']}", expanded=False):
                            st.json(trace["args"])
                    elif trace["type"] == "tool_output":
                        with st.expander(f"📤 Raw Output · {trace['name']}", expanded=False):
                            st.code(trace["content"], language="text")
            st.markdown(entry["content"])

    # Accept input from either chat box or quick-prompt button
    typed_input = st.chat_input("Query fleet telemetry, corridor hazards, or SOP compliance thresholds...")
    user_input = typed_input or st.session_state.pending_prompt
    if st.session_state.pending_prompt and not typed_input:
        st.session_state.pending_prompt = None

    if user_input:
        st.session_state.ui_messages.append({"role": "user", "content": user_input})
        with st.chat_message("user", avatar="👤"):
            st.markdown(user_input)

        with st.chat_message("assistant", avatar="🤖"):
            final_response = ""
            current_traces = []

            with st.status("🧠 Initializing Core Reasoner Node...", expanded=True) as status:
                events = fde_agent.stream(
                    {"messages": [HumanMessage(content=user_input)]},
                    config=thread_config,
                    stream_mode="updates"
                )

                for event in events:
                    for node_name, node_state in event.items():

                        if node_name == "reasoner":
                            latest_msg = node_state["messages"][-1]

                            # A. Intercept Tool Call Requests (Inputs)
                            if hasattr(latest_msg, "tool_calls") and latest_msg.tool_calls:
                                status.update(label="🧠 Generating structured tool parameters...")
                                for tool_call in latest_msg.tool_calls:
                                    st.markdown(
                                        f'<div class="trace-badge">⚡ {html.escape(tool_call["name"])}</div>',
                                        unsafe_allow_html=True
                                    )
                                    with st.expander(f"📥 Generated Input · {tool_call['name']}", expanded=False):
                                        st.json(tool_call['args'])

                                    current_traces.append({
                                        "type": "tool_input",
                                        "name": tool_call['name'],
                                        "args": tool_call['args']
                                    })

                                    write_audit_log(
                                        session_id=st.session_state.thread_id,
                                        node_name="reasoner",
                                        tool_name=tool_call['name'],
                                        content=json.dumps(tool_call['args'])
                                    )

                            # B. Intercept Final Generation
                            if latest_msg.content:
                                final_response = latest_msg.content
                                status.update(label="📝 Synthesizing operational resolution report...")

                                write_audit_log(
                                    session_id=st.session_state.thread_id,
                                    node_name="reasoner_final",
                                    tool_name="LLM Text Synthesis",
                                    content=final_response
                                )

                        elif node_name == "tools":
                            status.update(label="🔧 Executing enterprise subsystem tools...")
                            for msg in node_state.get("messages", []):
                                if isinstance(msg, ToolMessage):
                                    with st.expander(f"📤 Raw Output · {msg.name}", expanded=False):
                                        st.code(msg.content, language="text")

                                    current_traces.append({
                                        "type": "tool_output",
                                        "name": msg.name,
                                        "content": msg.content
                                    })

                                    write_audit_log(
                                        session_id=st.session_state.thread_id,
                                        node_name="tools",
                                        tool_name=msg.name,
                                        content=msg.content
                                    )

                status.update(label="Incident Matrix Evaluation Complete", state="complete", expanded=False)

            if final_response:
                st.markdown(final_response)
                st.session_state.ui_messages.append({
                    "role": "assistant",
                    "content": final_response,
                    "traces": current_traces
                })
            else:
                error_fallback = "⚠️ Execution Timeout: System engine encountered an unresolved processing edge case."
                st.error(error_fallback)


elif app_mode == "🗺️  Live Fleet Map":
    # ------------------------------------------
    # TAB 2: INTERACTIVE FLEET MAP (READ-ONLY)
    # ------------------------------------------
    st.markdown("""
    <div class="hero-card">
        <div class="hero-eyebrow">🗺️ Geospatial Telemetry</div>
        <h1 class="hero-title">Live Cold-Chain Fleet Map</h1>
        <p class="hero-subtitle">
            Explore shipments from the sanitized <code>FDE_VIEWS.VW_ACTIVE_FLEET</code> view using
            the least-privilege <code>USR_FDE_RO</code> account. Color-coded by fresh-perishable SOP thresholds.
        </p>
    </div>
    """, unsafe_allow_html=True)

    fc1, fc2, fc3 = st.columns(3)
    with fc1:
        risk_filter = st.selectbox("Risk Classification", ["All", "High Risk", "Moderate Risk", "Low Risk"])
    with fc2:
        temp_filter = st.selectbox(
            "Temperature Status",
            ["All", "Critical Breach (> 4.0°C)", "Compliant (0.0–4.0°C)", "Sub-Zero (< 0.0°C)"]
        )
    with fc3:
        row_limit = st.slider("Max Shipments Shown", min_value=100, max_value=3000, value=600, step=100)

    try:
        where_clauses = []
        params = {}
        if risk_filter != "All":
            where_clauses.append("Risk_Classification = :risk")
            params["risk"] = risk_filter
        if temp_filter == "Critical Breach (> 4.0°C)":
            where_clauses.append("Current_Temperature_C > 4.0")
        elif temp_filter == "Compliant (0.0–4.0°C)":
            where_clauses.append("Current_Temperature_C >= 0.0 AND Current_Temperature_C <= 4.0")
        elif temp_filter == "Sub-Zero (< 0.0°C)":
            where_clauses.append("Current_Temperature_C < 0.0")

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
        map_query = f"""
            SELECT TOP {int(row_limit)}
                Timestamp, Latitude, Longitude, Current_Temperature_C,
                Risk_Classification, Delay_Probability, Port_Congestion_Level, Route_Risk_Index
            FROM FDE_VIEWS.VW_ACTIVE_FLEET
            {where_sql}
            ORDER BY Timestamp DESC
        """
        with get_log_engine().connect() as conn:
            map_df = pd.read_sql(text(map_query), conn, params=params)

        if map_df.empty:
            st.info("No shipments match the selected filters.")
        else:
            def _point_color(t):
                if t > 4.0:
                    return [239, 68, 68, 200]    # Red — Critical breach
                if t < 0.0:
                    return [245, 158, 11, 185]   # Amber — Sub-zero over-cooling
                return [16, 185, 129, 210]       # Emerald — Compliant 0-4°C

            map_df["color"] = map_df["Current_Temperature_C"].apply(_point_color)
            map_df["temp_str"] = map_df["Current_Temperature_C"].map(lambda x: f"{x:.2f}°C")
            map_df["delay_str"] = map_df["Delay_Probability"].map(lambda x: f"{x:.2f}")
            map_df["port_str"] = map_df["Port_Congestion_Level"].map(lambda x: f"{x:.2f}")
            map_df["time_str"] = map_df["Timestamp"].astype(str)

            breach_cnt = int((map_df["Current_Temperature_C"] > 4.0).sum())
            tier2_cnt = int(((map_df["Risk_Classification"] == "High Risk") & (map_df["Delay_Probability"] > 0.65)).sum())
            avg_port = float(map_df["Port_Congestion_Level"].mean())

            m1, m2, m3, m4 = st.columns(4)
            with m1:
                st.markdown(f'<div class="kpi-card"><div class="kpi-label">Shipments Shown</div><div class="kpi-value kpi-accent">{len(map_df)}</div></div>', unsafe_allow_html=True)
            with m2:
                st.markdown(f'<div class="kpi-card"><div class="kpi-label">Breaches (&gt; 4°C)</div><div class="kpi-value" style="color:#F87171;">{breach_cnt}</div></div>', unsafe_allow_html=True)
            with m3:
                st.markdown(f'<div class="kpi-card"><div class="kpi-label">Tier 2 Triggers</div><div class="kpi-value" style="color:#FBBF24;">{tier2_cnt}</div></div>', unsafe_allow_html=True)
            with m4:
                st.markdown(f'<div class="kpi-card"><div class="kpi-label">Avg Port Index</div><div class="kpi-value">{avg_port:.2f}</div></div>', unsafe_allow_html=True)

            st.caption("🔴 Critical Breach (`> 4.0°C`) &nbsp;•&nbsp; 🟠 Sub-Zero (`< 0.0°C`) &nbsp;•&nbsp; 🟢 Compliant (`0.0–4.0°C`)")

            layer = pdk.Layer(
                "ScatterplotLayer",
                data=map_df,
                get_position="[Longitude, Latitude]",
                get_fill_color="color",
                get_radius=24000,
                radius_min_pixels=4,
                radius_max_pixels=12,
                pickable=True,
                auto_highlight=True,
            )
            view_state = pdk.ViewState(
                latitude=float(map_df["Latitude"].mean()),
                longitude=float(map_df["Longitude"].mean()),
                zoom=3.6,
                pitch=0,
            )
            st.pydeck_chart(
                pdk.Deck(
                    layers=[layer],
                    initial_view_state=view_state,
                    map_style=None,
                    tooltip={
                        "html": "<b>{Risk_Classification}</b><br/>Temp: <b>{temp_str}</b><br/>Delay Prob: {delay_str}<br/>Port Index: {port_str}<br/>Time: {time_str}",
                        "style": {"backgroundColor": "#111A2E", "color": "#F1F5F9", "border": "1px solid #38BDF8"},
                    },
                ),
                use_container_width=True,
            )

            with st.expander("📋 View Filtered Telemetry Table", expanded=False):
                display_cols = [
                    "Timestamp", "Latitude", "Longitude", "Current_Temperature_C",
                    "Risk_Classification", "Delay_Probability", "Port_Congestion_Level", "Route_Risk_Index"
                ]
                st.dataframe(map_df[display_cols], hide_index=True, use_container_width=True)
    except Exception as e:
        st.error(f"Could not load fleet map telemetry: {e}")


elif app_mode == "🛡️  Security & Audit Logs":
    # ------------------------------------------
    # TAB 2: AUDIT LOG VIEWER (ADMIN CREDENTIALS)
    # ------------------------------------------
    st.markdown("""
    <div class="hero-card">
        <div class="hero-eyebrow">🛡️ Zero-Trust Governance</div>
        <h1 class="hero-title">Enterprise Agent Audit Trail</h1>
        <p class="hero-subtitle">
            Inspect append-only execution records stored in <code>FDE_VIEWS.AgentAuditLog</code>.
            The AI service account has <code>INSERT</code> permission only and cannot read or alter logs.
        </p>
    </div>
    """, unsafe_allow_html=True)

    with st.form("admin_auth_form"):
        st.markdown("#### Database Administrator Sign-In")
        st.caption("Authenticate with the high-privilege credentials configured as `SQL_ADMIN_USER` / `SQL_ADMIN_PASSWORD` in `.env`.")
        col1, col2 = st.columns(2)
        with col1:
            input_user = st.text_input("Admin Username", value=os.getenv("SQL_ADMIN_USER", ""))
        with col2:
            input_pass = st.text_input("Admin Password", type="password", value="", placeholder="Enter SQL admin password")

        submit_admin = st.form_submit_button("🔓  Authenticate & Load Audit Logs", use_container_width=True)

    if submit_admin:
        expected_admin_user = os.getenv("SQL_ADMIN_USER")
        expected_admin_pass = os.getenv("SQL_ADMIN_PASSWORD")

        if not expected_admin_user or not expected_admin_pass:
            st.error("❌ `SQL_ADMIN_USER` / `SQL_ADMIN_PASSWORD` are not configured in `.env`.")
        elif input_user == expected_admin_user and input_pass == expected_admin_pass:
            admin_engine = None
            try:
                admin_params = urllib.parse.quote_plus(
                    "DRIVER={ODBC Driver 18 for SQL Server};"
                    f"SERVER={db_host},{db_port};"
                    "DATABASE=master;"
                    f"UID={input_user};"
                    f"PWD={input_pass};"
                    "Encrypt=no;"
                    "TrustServerCertificate=yes;"
                )
                admin_engine = create_engine(f"mssql+pyodbc:///?odbc_connect={admin_params}")

                with admin_engine.connect() as conn:
                    query = """
                        SELECT LogID, Timestamp, SessionID, NodeExecuted, ToolName, Content
                        FROM FDE_VIEWS.AgentAuditLog
                        ORDER BY Timestamp DESC
                    """
                    df = pd.read_sql(query, conn)

                st.success("✅ Authenticated as Database Administrator.")

                if not df.empty:
                    k1, k2, k3 = st.columns(3)
                    with k1:
                        st.markdown(f"""
                        <div class="kpi-card">
                            <div class="kpi-label">Total Audit Events</div>
                            <div class="kpi-value kpi-accent">{len(df)}</div>
                        </div>
                        """, unsafe_allow_html=True)
                    with k2:
                        st.markdown(f"""
                        <div class="kpi-card">
                            <div class="kpi-label">Unique Sessions</div>
                            <div class="kpi-value">{df['SessionID'].nunique()}</div>
                        </div>
                        """, unsafe_allow_html=True)
                    with k3:
                        tool_events = int((df['NodeExecuted'] == 'tools').sum())
                        st.markdown(f"""
                        <div class="kpi-card">
                            <div class="kpi-label">Tool Executions</div>
                            <div class="kpi-value">{tool_events}</div>
                        </div>
                        """, unsafe_allow_html=True)

                    csv_bytes = df.to_csv(index=False).encode("utf-8")
                    st.download_button(
                        label="⬇️  Export Audit Log (CSV)",
                        data=csv_bytes,
                        file_name="cryoguard_agent_audit_log.csv",
                        mime="text/csv",
                        use_container_width=False,
                    )

                    st.dataframe(
                        df,
                        column_config={
                            "LogID": st.column_config.NumberColumn("ID", format="%d"),
                            "Timestamp": st.column_config.DatetimeColumn("Execution Time", format="DD/MM/YYYY · h:mm a"),
                            "SessionID": "Session Token",
                            "NodeExecuted": "Graph Node",
                            "ToolName": "Tool / Stage",
                            "Content": "Raw Payload Data"
                        },
                        hide_index=True,
                        use_container_width=True,
                        height=540
                    )
                else:
                    st.info("No audit logs found yet. Run a query in the Dispatch Console first.")

            except Exception as e:
                st.error(f"Database Query Failed: {e}")
            finally:
                if admin_engine is not None:
                    admin_engine.dispose()
        else:
            st.error("❌ Invalid Administrator Credentials.")

st.markdown(
    '<div class="app-footer">CryoGuard AI · Cold-Chain Control Tower &nbsp;|&nbsp; '
    'Built with LangGraph · MSSQL RBAC · Pinecone RAG · Streamlit</div>',
    unsafe_allow_html=True
)