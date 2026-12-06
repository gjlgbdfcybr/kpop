import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from common import ApiError, identifier, request, serve, text

ROOT = Path(os.getenv("DATA_DIR", "data/gateway"))
ROOT.mkdir(parents=True, exist_ok=True)
DB = ROOT / "submissions.sqlite"
STORE = os.getenv("STORE_URL", "http://localhost:8001")
ANALYZE = os.getenv("ANALYZE_URL", "http://localhost:8002")
with sqlite3.connect(DB) as db:
    db.execute("CREATE TABLE IF NOT EXISTS submissions (id TEXT PRIMARY KEY, assignment TEXT NOT NULL, submission TEXT NOT NULL)")


def save(submission):
    with sqlite3.connect(DB) as db:
        db.execute("INSERT OR REPLACE INTO submissions VALUES (?, ?, ?)",
                   (submission["submission_id"], submission["assignment_id"], json.dumps(submission)))


def load(submission_id):
    with sqlite3.connect(DB) as db:
        row = db.execute("SELECT submission FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    if not row:
        raise ApiError(404, "Submission not found")
    return json.loads(row[0])


def analyze(submission):
    try:
        report = request(ANALYZE + "/reports", submission)
    except ApiError as error:
        submission["status"] = "analysis_error"
        save(submission)
        raise ApiError(error.status, "Analysis failed; submission saved. Retry with POST /submissions/{id}/retry", submission=submission, cause=error.body)
    submission["status"] = report["status"]
    save(submission)
    return {"submission": submission, "report": report}


def assignment_summary(assignment):
    reports = request(ANALYZE + "/assignments/" + assignment + "/reports")["reports"]
    by_id = {report["submission_id"]: report for report in reports}
    with sqlite3.connect(DB) as db:
        rows = db.execute("SELECT submission FROM submissions WHERE assignment = ? ORDER BY rowid", (assignment,)).fetchall()
    summary = {"assignment_id": assignment, "total": len(rows),
               "passed": 0, "failed": 0, "unresolved": 0, "items": []}
    for row in rows:
        submission = json.loads(row[0])
        report = by_id.get(submission["submission_id"])
        summary["items"].append({"submission": submission, "report": report})
        if report is None:
            summary["unresolved"] += 1
        elif report["success"]:
            summary["passed"] += 1
        else:
            summary["failed"] += 1
    return summary


def route(method, path, data):
    if method == "GET" and path == "/":
        return 200, Path(__file__).with_name("index.html").read_text(encoding="utf-8")
    if method == "POST" and path == "/submissions":
        student = text(data, "student")
        assignment = identifier(text(data, "assignment_id"))
        filename = text(data, "filename")
        artifact = request(STORE + "/artifacts", {"filename": filename, "content_base64": data.get("content_base64")})
        submission = {"submission_id": uuid.uuid4().hex, "assignment_id": assignment,
                      "student": student, "artifact_id": artifact["artifact_id"],
                      "created_at": datetime.now(timezone.utc).isoformat(), "status": "pending"}
        save(submission)
        return 201, analyze(submission)
    if path.startswith("/submissions/"):
        suffix = path.removeprefix("/submissions/")
        if method == "POST" and suffix.endswith("/retry"):
            submission = load(identifier(suffix[:-len("/retry")]))
            return 200, analyze(submission)
        if method == "GET":
            return 200, load(identifier(suffix))
    if method == "GET" and path.startswith("/artifacts/"):
        return 200, request(STORE + path)
    if method == "GET" and path.startswith("/reports/"):
        return 200, request(ANALYZE + path)
    if method == "GET" and path.startswith("/assignments/") and path.endswith("/reports"):
        assignment = identifier(path[len("/assignments/"):-len("/reports")])
        return 200, assignment_summary(assignment)
    raise ApiError(404, "Route not found")


if __name__ == "__main__":
    serve(route)
