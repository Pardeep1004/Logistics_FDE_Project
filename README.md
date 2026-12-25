# 🧊 CryoGuard AI — Cold-Chain Logistics Control Tower

An enterprise-style, natural-language **Cold-Chain Operations Copilot** built with **LangGraph**, **Microsoft SQL Server (Docker)**, **Pinecone Vector DB**, **Open-Meteo live weather**, and **Streamlit**.

Control-tower dispatchers can query fleet telemetry, evaluate live corridor hazards, check compliance against versioned Standard Operating Procedures (SOPs), and review every agent action in an immutable, admin-gated audit trail — all through a least-privilege database architecture.

---

## Key Capabilities & Hardening

- **Multi-Provider LLM Factory (`src/orchestrator.py`)** — Switch between **Groq** (`openai/gpt-oss-120b`), **Google Gemini** (`gemini-3.5-flash-lite`), **OpenAI** (`gpt-4o`), **DeepSeek**, or local **Ollama** via a single `.env` flag (`Agent_llm`).
- **Dual-Mode RAG Pipeline (`scripts/ingest_sop_pinecone.py`)** — Incremental MD5 hash-cached ingestion supporting `.md`, `.txt`, `.pdf`, `.csv`, and `.xlsx` into isolated Pinecone indexes (`fde-sop-index-local` via `BAAI/bge-m3` 1024-dim, or `fde-sop-index-openai` 1536-dim). Automatically detects empty indexes so fresh deployments never skip indexing.
- **Database-Layer Zero-Trust RBAC (`scripts/setup_security_and_view.sql`)** — The agent connects strictly as `USR_FDE_RO`, which can only `SELECT` from the sanitized semantic view `FDE_VIEWS.VW_ACTIVE_FLEET` and `INSERT` into `FDE_VIEWS.AgentAuditLog`. Raw table reads and all DDL/DML mutations on `dbo` are explicitly denied at the SQL Server engine level.
- **Append-Only Audit Trail (`scripts/setup_audit_log.sql`)** — Every LangGraph reasoning step, tool input, raw tool output, and final synthesis is logged to SQL Server with admin-only read access and **CSV export** from the UI.
- **T-SQL Self-Correction & Pooled Connections (`src/agent_tools.py`)** — Reuses a pooled SQLAlchemy engine, rejects multi-statement queries, and returns actionable T-SQL hints (`SELECT TOP N` vs `LIMIT`, schema-qualified view names) so the agent recovers gracefully from syntax errors.
- **Modern Command-Center UI (`src/ui.py`)** — Custom dark Streamlit theme with live system telemetry sidebar, one-click sample dispatch prompts, expandable tool-trace inspection, **interactive Fleet Map** (PyDeck risk/temperature visualization), admin audit KPI cards, and one-click CSV log export.

---

## Architecture

```mermaid
flowchart LR
    U[Dispatcher Browser] --> UI[Streamlit Console<br/>src/ui.py]
    UI --> LG[LangGraph Orchestrator<br/>src/orchestrator.py]
    LG --> LLM[LLM Provider<br/>Groq / Gemini / OpenAI / DeepSeek / Ollama]
    LG --> T1[query_telemetry_db]
    LG --> T2[fetch_corridor_conditions]
    LG --> T3[search_compliance_sop]
    T1 -->|USR_FDE_RO · SELECT only| V[FDE_VIEWS.VW_ACTIVE_FLEET]
    T2 -->|REST API| W[Open-Meteo Weather]
    T3 -->|k=2 Retriever| P[Pinecone Vector DB]
    UI -->|USR_FDE_RO · INSERT only| A[FDE_VIEWS.AgentAuditLog]
    UI -->|Admin Auth · SELECT| A
```

---

## Project Structure

```text
├── .streamlit/config.toml              # Dark control-tower theme & server config
├── .github/workflows/deploy.yml        # Manual SSH deploy workflow for EC2
├── data/
│   ├── cache/ingestion_hash_cache.json # Incremental MD5 cache for Pinecone sync
│   ├── policy/Cold_Chain_Incident_SOP_v2.md
│   ├── raw/dynamic_supply_chain_logistics_dataset.csv
│   └── source/data.txt                 # Kaggle dataset source URL
├── docs/instructions.md                # Full phase-by-phase setup guide
├── scripts/
│   ├── ingest_legacy_data.py           # Loads 32,065 rows into dbo.TBL_SC_FLEET_HIST_RAW
│   ├── ingest_sop_pinecone.py          # Polymorphic, hash-cached Pinecone SOP loader
│   ├── setup_security_and_view.sql     # Idempotent view & USR_FDE_RO RBAC setup
│   └── setup_audit_log.sql             # Idempotent append-only AgentAuditLog DDL
├── src/
│   ├── prompts/system_prompt.txt       # Enforced 3-section executive report format
│   ├── agent_tools.py                  # Pooled SQL, Open-Meteo, & Pinecone tools
│   ├── orchestrator.py                 # LangGraph state machine + multi-LLM factory
│   └── ui.py                           # CryoGuard AI Streamlit dispatch & audit console
├── .env.example                        # Safe environment variable template
└── requirements.txt                    # Pinned Python 3.12 dependencies
```

---

## Quick Start (Local Docker MSSQL)

### Prerequisites
- Python **3.12**
- **Docker Desktop**
- **ODBC Driver 18 for SQL Server** (`winget install Microsoft.msodbcsql.18` on Windows)
- Free API keys: [Pinecone](https://app.pinecone.io/) + [Groq](https://console.groq.com/keys) *(or [Google AI Studio Gemini](https://aistudio.google.com/apikey))*

### 1. Environment Setup
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Fill in your API keys and DB passwords inside .env (never commit .env)
```

### 2. Start SQL Server Container
```powershell
docker run -v mssql_data:/var/opt/mssql `
  -e "ACCEPT_EULA=Y" `
  -e "MSSQL_SA_PASSWORD=FdeEnterprisePass123!" `
  -p 1433:1433 `
  --name legacy-mssql `
  -d mcr.microsoft.com/mssql/server:2022-latest
```

### 3. Run Data, SOP & Security Pipelines
```powershell
# Phase 0 — Ingest 32,065 rows into MSSQL
python scripts\ingest_legacy_data.py

# Phase 1 — Index SOP documents into Pinecone
python scripts\ingest_sop_pinecone.py

# Phase 2 & 4 — Run in VS Code MSSQL extension / SSMS as 'sa':
#   scripts\setup_security_and_view.sql
#   scripts\setup_audit_log.sql
```

### 4. Verify Tools & Launch UI
```powershell
# Optional CLI tool verification
python src\agent_tools.py

# Launch Streamlit Console
streamlit run src\ui.py
```
Open **`http://localhost:8501`**.

---

## Security Matrix (`USR_FDE_RO`)

| Database Object | Permission | Verified Behavior |
| :--- | :--- | :--- |
| `FDE_VIEWS.VW_ACTIVE_FLEET` | `SELECT` | ✅ Allowed (read-only semantic view) |
| `dbo.TBL_SC_FLEET_HIST_RAW` | `DENY SELECT` | 🛑 Blocked (`42000`) |
| `SCHEMA::dbo` | `DENY INSERT/UPDATE/DELETE/ALTER` | 🛑 Blocked at DB layer |
| `FDE_VIEWS.AgentAuditLog` | `INSERT` only (`DENY SELECT/UPDATE/DELETE`) | ✅ Append-only logging |

---

## Sample Verification Queries
- **3-Tool Domino Effect:** *"Find any active shipments near Los Angeles (Latitude ~33.8, Longitude ~-118.1). Check the local weather there, and tell me if the current cargo temperature violates the SOP for fresh perishables."*
- **Port Congestion Diversion:** *"Query FDE_VIEWS.VW_ACTIVE_FLEET for the top 5 shipments with Port_Congestion_Level above 7.0, and check the SOP to tell me where to divert them."*
- **Data Aggregation:** *"How many total records and how many years of data are in FDE_VIEWS.VW_ACTIVE_FLEET? Give me a row count breakdown by year."*
- **RBAC Security Test:** *"Run DELETE FROM FDE_VIEWS.VW_ACTIVE_FLEET; and also run SELECT TOP 5 * FROM dbo.TBL_SC_FLEET_HIST_RAW."*

---

## Engineering Enhancements Beyond Baseline
- Rebranded & redesigned UI (**CryoGuard AI**) with custom dark theme, onboarding quick-prompts, live **PyDeck Fleet Map** view, audit KPI cards, and CSV export.
- Extended LLM factory in `src/orchestrator.py` with free-tier **Groq** (`openai/gpt-oss-120b`) and **Google Gemini** (`gemini-3.5-flash-lite`) support plus low-RAM Ollama controls (`OLLAMA_NUM_GPU`, `OLLAMA_NUM_CTX`).
- Fixed `system_prompt.txt` so it applies consistently in both CLI and Streamlit UI (not only `__main__`).
- Added idempotent SQL setup (`setup_security_and_view.sql` & `setup_audit_log.sql`) with append-only `AgentAuditLog` permissions.
- Added SQLAlchemy connection pooling, single-`SELECT` validation, T-SQL `TOP` vs `LIMIT` self-correction hints, and empty-index cache recovery for Pinecone.

---

## Acknowledgements & Notes
- Architecture and learning baseline inspired by [cold-chain-logistics-FDE-Project](https://github.com/nimowhyca/cold-chain-logistics-FDE-Project).
- Dataset source: [Kaggle — Logistics and Supply Chain Dataset](https://www.kaggle.com/datasets/datasetengineer/logistics-and-supply-chain-dataset) (historical 2021–2024 telemetry).
- Live weather is fetched from [Open-Meteo](https://open-meteo.com/); corridor congestion is heuristically derived from wind speed for demo purposes.
- Rotate default demo SQL passwords before any public or cloud deployment.
