import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from src.database import get_connection, init_db
from src.governance.hitl_controller import HITLController
from src.governance.rbac import get_current_user, require_role
from src.models import (
    AdjudicateRequest,
    ExceptionApprovalRequest,
    FaultType,
    MetricState,
    PublishScorecardRequest,
    RejectWorkbookRequest,
    Role,
    SignOffRequest,
    WorkbookStatus,
)
from src.pipeline.anchor_engine import SemanticAnchorEngine
from src.pipeline.ingestion import IngestionWorker
from src.pipeline.parser import DependencyParser
from src.pipeline.repair_agent import RepairAgent
from src.pipeline.validator import ConstraintValidator

app = FastAPI(title="QualiTrack-AI & CQ-ARP Pipeline", version="1.0.0")

# Mount Frontend Presentation Tier (src/static/index.html)
STATIC_DIR = Path(__file__).parent / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

conn = get_connection()
init_db(conn)
hitl = HITLController(conn)

# In-memory cache of sanitized sheet cells for sandbox evaluation during adjudication
SHEET_CELLS_CACHE: Dict[str, Any] = {}
VALID_EXCEPTION_TOKENS: set = set()


@app.get("/")
def serve_frontend():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.post("/api/v1/workbooks/upload")
async def upload_workbook(
    department_id: str = Form(...),
    reporting_period: str = Form(...),
    file: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    require_role(Role.MANAGER, Role.ASSOCIATE)(user)
    raw_bytes = await file.read()

    # Filter 1: Ingestion & Macro Sanitization
    try:
        file_sha256, sheet_matrix, _wb = IngestionWorker.ingest(
            raw_bytes, file.filename or "upload.xlsx"
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    upload_id = f"upl_{uuid.uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    SHEET_CELLS_CACHE[upload_id] = {s: d["cells"] for s, d in sheet_matrix.items()}

    conn.execute(
        """
        INSERT INTO workbooks (upload_id, department_id, reporting_period, filename, file_sha256, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            upload_id,
            department_id,
            reporting_period,
            file.filename,
            file_sha256,
            WorkbookStatus.PROCESSING.value,
            now_iso,
        ),
    )

    # Filter 2: Formula Tokenizer, Cell Dependency Graph & Explicit Fault Scanner
    _dag, explicit_faults, healthy_formulas = DependencyParser.build_dag_and_isolate_faults(
        upload_id, department_id, sheet_matrix
    )

    # Filter 3: Semantic Anchor Engine & Silent RANGE_DRIFT Screening
    all_faults, anchor_contexts, clean_pass_formulas = SemanticAnchorEngine.analyze(
        upload_id, department_id, sheet_matrix, explicit_faults, healthy_formulas
    )

    # Process clean formulas through Filter 5 (Constraint Validator)
    for item in clean_pass_formulas:
        sname = item["sheet_name"]
        coord = item["cell_coordinate"]
        raw_f = item["raw_formula"]
        cached_v = item["cached_value"]
        scells = sheet_matrix[sname]["cells"]

        is_valid, _violation_msg, num, den = ConstraintValidator.validate_rate_formula(
            raw_f, cached_v, scells
        )
        metric_id = f"met_{uuid.uuid4().hex[:8]}"
        if is_valid:
            conn.execute(
                """
                INSERT INTO metrics (
                    metric_id, upload_id, department_id, reporting_period, sheet_name,
                    cell_coordinate, indicator_name, raw_formula, verified_formula,
                    evaluated_value, numerator, denominator, state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metric_id,
                    upload_id,
                    department_id,
                    reporting_period,
                    sname,
                    coord,
                    f"{department_id}_{coord}",
                    raw_f,
                    raw_f,
                    cached_v if isinstance(cached_v, (int, float)) else None,
                    num,
                    den,
                    MetricState.AUTO_VALIDATED.value,
                ),
            )
        else:
            # Silent bounds violation (e.g., 134% compliance) intercepted by Filter 5
            fid = f"flt_{uuid.uuid4().hex[:8]}"
            conn.execute(
                """
                INSERT INTO faults (
                    fault_id, upload_id, department_id, sheet_name, cell_coordinate,
                    corrupted_formula, fault_type, status, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fid,
                    upload_id,
                    department_id,
                    sname,
                    coord,
                    raw_f,
                    FaultType.BOUNDS_VIOLATION.value,
                    MetricState.MANUAL_TRIAGE_REQUIRED.value,
                    now_iso,
                ),
            )
            conn.execute(
                """
                INSERT INTO metrics (
                    metric_id, upload_id, department_id, reporting_period, sheet_name,
                    cell_coordinate, indicator_name, raw_formula, evaluated_value,
                    numerator, denominator, state, fault_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metric_id,
                    upload_id,
                    department_id,
                    reporting_period,
                    sname,
                    coord,
                    f"{department_id}_{coord}",
                    raw_f,
                    cached_v if isinstance(cached_v, (int, float)) else None,
                    num,
                    den,
                    MetricState.MANUAL_TRIAGE_REQUIRED.value,
                    fid,
                ),
            )

    # Filter 4 & Filter 5: Bounded Repair Agent + Constraint Validation on Faults
    for f in all_faults:
        ctx = anchor_contexts[f.fault_id]
        scells = sheet_matrix[f.sheet_name]["cells"]
        proposal = RepairAgent.propose_repair(f, ctx, scells)

        fault_state = MetricState.MANUAL_TRIAGE_REQUIRED
        if proposal is not None:
            ok, eval_val = RepairAgent.sandbox_evaluate(proposal.proposed_formula, scells)
            valid_b, _, _, _ = ConstraintValidator.validate_rate_formula(
                proposal.proposed_formula, eval_val, scells
            )
            if ok and valid_b:
                fault_state = MetricState.AI_PATCH_PROPOSED
            else:
                proposal = None

        conn.execute(
            """
            INSERT INTO faults (
                fault_id, upload_id, department_id, sheet_name, cell_coordinate,
                corrupted_formula, fault_type, anchor_context_json, patch_proposal_json,
                status, detected_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f.fault_id,
                upload_id,
                department_id,
                f.sheet_name,
                f.cell_coordinate,
                f.corrupted_formula,
                f.fault_type.value,
                ctx.model_dump_json(),
                proposal.model_dump_json() if proposal else None,
                fault_state.value,
                f.detected_at,
            ),
        )
        conn.execute(
            """
            INSERT INTO metrics (
                metric_id, upload_id, department_id, reporting_period, sheet_name,
                cell_coordinate, indicator_name, raw_formula, state, fault_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"met_{uuid.uuid4().hex[:8]}",
                upload_id,
                department_id,
                reporting_period,
                f.sheet_name,
                f.cell_coordinate,
                f"{department_id}_{f.cell_coordinate}",
                f.corrupted_formula,
                fault_state.value,
                f.fault_id,
            ),
        )

    conn.execute(
        "UPDATE workbooks SET status = ? WHERE upload_id = ?",
        (WorkbookStatus.IN_REVIEW.value, upload_id),
    )
    hitl.append_audit_event(
        event_type="WORKBOOK_INGESTED",
        reviewer_id=user["user_id"],
        reviewer_role=user["role"].value,
        rationale=f"Ingested {file.filename} ({len(all_faults)} faults isolated)",
        upload_id=upload_id,
        source_file_sha256=file_sha256,
    )
    conn.commit()

    return {
        "upload_id": upload_id,
        "department_id": department_id,
        "status": WorkbookStatus.IN_REVIEW.value,
        "file_sha256": file_sha256,
        "faults_detected": conn.execute(
            "SELECT COUNT(*) AS c FROM faults WHERE upload_id = ?", (upload_id,)
        ).fetchone()["c"],
    }


@app.get("/api/v1/workbooks/{upload_id}/status")
def get_workbook_status(upload_id: str, user: dict = Depends(get_current_user)):
    wb = conn.execute("SELECT * FROM workbooks WHERE upload_id = ?", (upload_id,)).fetchone()
    if not wb:
        raise HTTPException(status_code=404, detail="Workbook not found")
    return dict(wb)


@app.get("/api/v1/workbooks/{upload_id}/faults")
def list_workbook_faults(upload_id: str, user: dict = Depends(get_current_user)):
    require_role(Role.ASSOCIATE, Role.DIRECTOR)(user)
    rows = conn.execute("SELECT * FROM faults WHERE upload_id = ?", (upload_id,)).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["anchor_context"] = (
            json.loads(d.pop("anchor_context_json")) if d["anchor_context_json"] else None
        )
        d["patch_proposal"] = (
            json.loads(d.pop("patch_proposal_json")) if d["patch_proposal_json"] else None
        )
        items.append(d)
    return {"upload_id": upload_id, "faults_detected": len(items), "items": items}


@app.get("/api/v1/workbooks/{upload_id}/health-digest")
def get_health_digest(upload_id: str, user: dict = Depends(get_current_user)):
    require_role(Role.ASSOCIATE)(user)
    return hitl.get_health_digest(upload_id, user)


@app.post("/api/v1/faults/{fault_id}/adjudicate")
def adjudicate_fault(
    fault_id: str, req: AdjudicateRequest, user: dict = Depends(get_current_user)
):
    require_role(Role.ASSOCIATE)(user)
    return hitl.adjudicate_fault(fault_id, req, user, SHEET_CELLS_CACHE)


@app.post("/api/v1/workbooks/{upload_id}/sign-off")
def sign_off_workbook(
    upload_id: str, req: SignOffRequest, user: dict = Depends(get_current_user)
):
    require_role(Role.ASSOCIATE)(user)
    return hitl.batch_sign_off(upload_id, req, user)


@app.post("/api/v1/workbooks/{upload_id}/reject")
def reject_workbook(
    upload_id: str, req: RejectWorkbookRequest, user: dict = Depends(get_current_user)
):
    require_role(Role.ASSOCIATE)(user)
    return hitl.reject_workbook(upload_id, req, user)


@app.post("/api/v1/scorecards/{period}/exception-approval")
def director_exception_approval(
    period: str, req: ExceptionApprovalRequest, user: dict = Depends(get_current_user)
):
    require_role(Role.DIRECTOR)(user)
    token = f"exc_{period}_{uuid.uuid4().hex[:10]}"
    VALID_EXCEPTION_TOKENS.add(token)
    audit_id = hitl.append_audit_event(
        event_type="DIRECTOR_EXCEPTION_APPROVED",
        reviewer_id=user["user_id"],
        reviewer_role=user["role"].value,
        rationale=f"[{req.department_id}] {req.justification}",
    )
    conn.commit()
    return {"period": period, "exception_token": token, "audit_id": audit_id}


@app.post("/api/v1/scorecards/{period}/publish")
def publish_scorecard(
    period: str, req: PublishScorecardRequest, user: dict = Depends(get_current_user)
):
    require_role(Role.ASSOCIATE)(user)
    return hitl.publish_scorecard(period, req, user, VALID_EXCEPTION_TOKENS)


@app.get("/api/v1/scorecards/monthly")
def get_monthly_scorecard(period: str, user: dict = Depends(get_current_user)):
    pub = conn.execute(
        "SELECT * FROM scorecards WHERE reporting_period = ? ORDER BY version DESC LIMIT 1",
        (period,),
    ).fetchone()
    if not pub:
        raise HTTPException(status_code=404, detail="No published scorecard for period")
    d = dict(pub)
    d["metrics"] = json.loads(d.pop("payload_json"))
    return d


@app.get("/api/v1/audit/{audit_id}")
def get_audit_entry(audit_id: str, user: dict = Depends(get_current_user)):
    row = conn.execute("SELECT * FROM audit_ledger WHERE audit_id = ?", (audit_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Audit entry not found")
    return dict(row)
