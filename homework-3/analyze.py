import base64
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from common import ApiError, identifier, request, serve, text

ROOT = Path(os.getenv("DATA_DIR", "data/analyze"))
ROOT.mkdir(parents=True, exist_ok=True)
DB = ROOT / "reports.sqlite"
STORE = os.getenv("STORE_URL", "http://localhost:8001")
with sqlite3.connect(DB) as db:
    db.execute("CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, assignment TEXT NOT NULL, report TEXT NOT NULL)")


def route(method, path, data):
    if method == "POST" and path == "/reports":
        submission_id = identifier(text(data, "submission_id"))
        assignment = identifier(text(data, "assignment_id"))
        student = text(data, "student")
        artifact_id = identifier(text(data, "artifact_id"))
        artifact = request(STORE + "/artifacts/" + artifact_id)
        content = base64.b64decode(artifact["content_base64"])
        success = bool(content.strip())
        report = {"submission_id": submission_id, "assignment_id": assignment,
                  "student": student, "artifact_id": artifact_id,
                  "status": "passed" if success else "failed", "success": success,
                  "details": "Nonempty file. Heuristic only; code was not compiled." if success else "File is empty or contains only whitespace.",
                  "checked_at": datetime.now(timezone.utc).isoformat()}
        with sqlite3.connect(DB) as db:
            db.execute("INSERT OR IGNORE INTO reports VALUES (?, ?, ?)", (submission_id, assignment, json.dumps(report)))
            saved = db.execute("SELECT report FROM reports WHERE id = ?", (submission_id,)).fetchone()
        return 200, json.loads(saved[0])
    if method == "GET" and path.startswith("/reports/"):
        submission_id = identifier(path.removeprefix("/reports/"))
        with sqlite3.connect(DB) as db:
            row = db.execute("SELECT report FROM reports WHERE id = ?", (submission_id,)).fetchone()
        if not row:
            raise ApiError(404, "Report not found")
        return 200, json.loads(row[0])
    if method == "GET" and path.startswith("/assignments/") and path.endswith("/reports"):
        assignment = identifier(path[len("/assignments/"):-len("/reports")])
        with sqlite3.connect(DB) as db:
            rows = db.execute("SELECT report FROM reports WHERE assignment = ? ORDER BY rowid", (assignment,)).fetchall()
        return 200, {"reports": [json.loads(row[0]) for row in rows]}
    raise ApiError(404, "Route not found")


if __name__ == "__main__":
    serve(route)
