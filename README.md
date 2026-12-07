# QualiTrack-AI: Clinical Quality Audit & Formula Repair Pipeline (CQ-ARP)

**Author:** Abigail Evans (`evansabigail2025@fau.edu`)  
**Course:** CEN 4010 — Principles of Software Engineering  
**GitHub Repository:** https://github.com/abigailevans876/qualitrack-ai

## Live Demonstration / Quick Start

Live demonstration: [https://abigailevans876.github.io/qualitrack-ai/](https://abigailevans876.github.io/qualitrack-ai/)

Run the test suite:

```bash
python -m pytest -v
```

QualiTrack-AI is a bounded, human-governed clinical quality validation and formula repair platform designed for Florida acute-care hospitals. It automates the ingestion, parsing, semantic anchoring, confidence-gated repair ($C \ge 0.85$), and regulatory bounds validation ($0\% \le \text{rate} \le 100\%$) of decentralized departmental quality workbooks tracking The Joint Commission (TJC), CMS, Florida AHCA/DOH, and internal operational KPIs.

---

## Why QualiTrack-AI?

Hospital quality teams aggregate monthly compliance metrics across 18 clinical and support departments using desktop Excel workbooks. Routine layout edits, inserted rows, moved network drives, and fiscal-vs-calendar-year denominator mismatches frequently introduce both explicit formula faults (`#REF!`, `#DIV/0!`, `#VALUE!`) and silent `RANGE_DRIFT` errors. QualiTrack-AI resolves this by:

- **Sanitizing & Fingerprinting Uploads:** Computing SHA-256 file checksums and stripping executable VBA macros upon intake.
- **Detecting Explicit & Silent Faults:** Parsing formula Abstract Syntax Trees (ASTs) and comparing table headers/footers against semantic anchors to catch silent `RANGE_DRIFT`.
- **Synthesizing Confidence-Gated Repairs:** Generating candidate patches with a sandboxed compiler pre-check and routing anything below $C = 0.85$ or $>30\%$ layout drift to manual review.
- **Enforcing Regulatory & Governance Guardrails:** Blocking out-of-bounds metrics ($>100\%$ or $<0\%$), enforcing Role-Based Access Control (RBAC), requiring Metric Health Digest verification (`DIGEST_VIEWED`) before sign-off, and recording every action in an append-only SHA-256 audit ledger.

---

## Solution Architecture Overview

QualiTrack-AI follows a **Data Intelligence** reference architecture pairing a sequential **Pipe-and-Filter engine (CQ-ARP)** with an event-driven **Service-Oriented governance layer**:

* **Presentation Layer (`qualitrack-demo.html` & `src/static/index.html`):** Standalone interactive portal supporting four views (`UploadPortal`, `HITLWorkspace`, `ScorecardViewer`, and `AuditLedger`) with role-based context switching.
* **CQ-ARP Pipeline (`src/pipeline/`):**
  * `ingestion.py` **(Filter 1):** File checksum hashing, macro stripping, and sheet matrix extraction.
  * `parser.py` **(Filter 2):** Formula tokenization, dependency DAG construction, and explicit fault isolation (`REF_ERROR`, `DIV_ZERO`, `VALUE_ERROR`, `BROKEN_PATH`).
  * `anchor_engine.py` **(Filter 3):** Semantic header/footer table anchoring, silent `RANGE_DRIFT` detection, and $>30\%$ template drift suspension.
  * `repair_agent.py` **(Filter 4):** Candidate formula patch synthesis, sandboxed compiler evaluation, and $C \ge 0.85$ confidence gating.
  * `validator.py` **(Filter 5):** Regulatory bounds enforcement ($0\% \le \text{rate} \le 100\%$, numerator $\le$ denominator) across both repaired and healthy metrics.
* **Governance & Persistence (`src/governance/`, `src/main.py`, `src/database.py`, `src/models.py`):** Enforces RBAC (`Department_Nurse_Manager`, `Quality_Associate`, `Director_Clinical_Quality`, `VP_Clinical_Quality`), Metric Health Digest hash verification, Day-5 Director exception sign-off, and immutable SHA-256 audit logging.

---

## Repository Structure

```text
qualitrack-ai/
├── README.md
├── LICENSE
├── CONTRIBUTING.md
├── .gitignore
├── requirements.txt
├── run_app.py
├── index.html
├── qualitrack-demo.html              # Zero-setup standalone hospital portal demo
├── data/
│   └── synthetic_workbooks/          # 100% synthetic, PHI-free 22-workbook corpus
│       ├── departments/              # 18 clinical & support unit CY2026 workbooks
│       ├── shared_scorecard_feeds/   # Finance FY Patient Days, IC CY Patient Days, Hand Hygiene
│       └── unit_shift_logs/          # Subsidiary shift log (May_Surgical_Floor_Log_v2.xlsx)
├── scripts/
│   ├── __init__.py
│   └── generate_benchmark.py         # Deterministic 17-workbook / 40-fault benchmark generator
├── src/
│   ├── __init__.py
│   ├── main.py                       # FastAPI REST endpoints & pipeline orchestration
│   ├── models.py                     # Pydantic schemas, enums, and state models
│   ├── database.py                   # SQLite persistence & append-only SHA-256 audit ledger
│   ├── pipeline/
│   │   ├── __init__.py
│   │   ├── ingestion.py
│   │   ├── parser.py
│   │   ├── anchor_engine.py
│   │   ├── repair_agent.py
│   │   └── validator.py
│   ├── governance/
│   │   ├── __init__.py
│   │   ├── hitl_controller.py
│   │   └── rbac.py
│   └── static/
│       └── index.html
└── tests/
    └── test_qualitrack.py            # Automated end-to-end validation & governance suite