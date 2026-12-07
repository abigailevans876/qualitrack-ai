# QualiTrack-AI: Clinical Quality Audit & Formula Repair Pipeline (CQ-ARP)

[![Tests](https://github.com/abigailevans876/qualitrack-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/abigailevans876/qualitrack-ai/actions/workflows/tests.yml)

**Author:** Abigail Evans (`evansabigail2025@fau.edu`)  
**Course:** CEN 4010 — Principles of Software Engineering  
**GitHub Repository:** https://github.com/abigailevans876/qualitrack-ai

## Live Demonstration / Quick Start

**Live GitHub Pages demo:** [https://abigailevans876.github.io/qualitrack-ai/](https://abigailevans876.github.io/qualitrack-ai/)

### Prerequisites

- Python 3.10 or newer
- `pip`

### Setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

### Run the application

Start the FastAPI application and its API-connected interface with:

```bash
uvicorn src.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). The convenience launcher also starts Uvicorn and opens a browser:

```bash
python run_app.py
```

### Run the tests

```bash
python -m pytest -v
```

QualiTrack-AI is a bounded, human-governed clinical quality validation and formula repair prototype for Florida acute-care hospitals. It demonstrates workbook ingestion, formula tokenization, semantic anchoring, confidence-gated repair (`C >= 0.85`), and regulatory bounds validation (`0% <= rate <= 100%`) for quality measures.

## Why QualiTrack-AI?

Hospital quality teams aggregate monthly compliance metrics across clinical and support departments using desktop Excel workbooks. Routine layout edits, inserted rows, moved network drives, and fiscal-vs-calendar-year denominator mismatches can introduce explicit formula faults (`#REF!`, `#DIV/0!`, `#VALUE!`) and silent `RANGE_DRIFT` errors. QualiTrack-AI demonstrates:

- **Sanitizing and fingerprinting uploads:** Computing SHA-256 file checksums and stripping executable VBA macros upon intake.
- **Detecting explicit and silent faults:** Tokenizing formulas with `openpyxl.formula.Tokenizer`, extracting cell references, and comparing table headers/footers with semantic anchors to catch silent `RANGE_DRIFT`.
- **Proposing bounded repairs:** Applying a deterministic heuristic to propose formula patches, checking supported formulas with a bounded evaluator, and withholding proposals below `C = 0.85` or above `30%` layout drift.
- **Enforcing governance guardrails:** Rejecting metrics outside `0%` to `100%`, enforcing role-based access control (RBAC), requiring Metric Health Digest verification (`DIGEST_VIEWED`) before sign-off, and recording actions in an append-only SHA-256 audit ledger.

## Solution Architecture Overview

The CQ-ARP pipeline uses a sequential Pipe-and-Filter design with an event-driven governance layer:

- **GitHub Pages demo (`index.html`):** Standalone, sample-data interface; its upload and workflow interactions are simulated in the browser.
- **Local FastAPI interface (`src/static/index.html`):** API-connected interface served by the application at `/`.
- **Filter 1 — ingestion (`src/pipeline/ingestion.py`):** File checksum hashing, macro stripping, and sheet matrix extraction.
- **Filter 2 — parsing (`src/pipeline/parser.py`):** Formula tokenization with `openpyxl.formula.Tokenizer`, regex-based cell-reference extraction for the dependency graph, and explicit fault scanning. This is not a Python AST parser.
- **Filter 3 — anchoring (`src/pipeline/anchor_engine.py`):** Semantic header/footer anchoring, silent `RANGE_DRIFT` detection, and suspension when template drift exceeds `30%`.
- **Filter 4 — repair (`src/pipeline/repair_agent.py`):** Heuristic candidate formula reconstruction, bounded formula evaluation, and confidence gating at `C >= 0.85`.
- **Filter 5 — validation (`src/pipeline/validator.py`):** Enforces `0% <= rate <= 100%` and `numerator <= denominator` for repaired and healthy metrics.
- **Governance and persistence (`src/governance/`, `src/main.py`, `src/database.py`, `src/models.py`):** RBAC, Metric Health Digest verification, Day-5 Director exception sign-off, and append-only SHA-256 audit logging.

## Data guidance

The workbooks in `data/synthetic_workbooks/` are synthetic examples for development and testing. Do not add or upload real patient information, protected health information (PHI), or other sensitive clinical data.

## Known limitations / what's simulated

- The root GitHub Pages experience uses sample data and simulates browser-side upload/workflow interactions; it does not connect to the FastAPI backend. Use the local FastAPI application for API-connected workflows.
- Formula analysis tokenizes formula text with `openpyxl.formula.Tokenizer`; dependency references are extracted with a regular expression rather than a full Excel formula parser or Python AST.
- Formula repair is a deterministic heuristic stand-in, not a live AI/LLM service. It proposes formulas from semantic anchors and scores them using anchor match, token-sequence similarity, and a compiler pre-check.
- The bounded evaluator supports only same-column `SUM` ranges and direct cell-to-cell division. Other formula shapes fail the pre-check and are not automatically repaired.
- All included workbook data is synthetic; this prototype is not a production clinical system.

## Repository Structure

```text
qualitrack-ai/
├── .github/
│   └── workflows/
│       └── tests.yml                 # Pytest on pushes and pull requests
├── .gitignore
├── CONTRIBUTING.md
├── LICENSE
├── README.md
├── index.html                        # Canonical standalone GitHub Pages demo
├── requirements.txt
├── run_app.py
├── data/
│   └── synthetic_workbooks/          # Synthetic, PHI-free workbook corpus
│       ├── departments/
│       ├── shared_scorecard_feeds/
│       └── unit_shift_logs/
├── scripts/
│   ├── __init__.py
│   └── generate_benchmark.py
├── src/
│   ├── __init__.py
│   ├── main.py                       # FastAPI endpoints and orchestration
│   ├── models.py
│   ├── database.py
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
│       └── index.html                # API-connected local interface
└── tests/
    └── test_qualitrack.py
```
