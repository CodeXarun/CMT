import argparse
import csv
import io
import json
import mimetypes
import os
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from src.pipeline.deduplicator import deduplicate_applications
from src.pipeline.reader import read_applications
from src.pipeline.validator import validate_application

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BACKEND_DIR)
DEFAULT_INPUT_DIR = os.path.join(ROOT_DIR, "information")
DEFAULT_OUTPUT_DIR = os.path.join(ROOT_DIR, "output")
DEFAULT_FRONTEND_DIST = os.path.join(ROOT_DIR, "frontend", "dist")

VALID_DECISIONS = {
    "book_induction": "booked",
    "request_info": "needs_info",
    "decline": "declined",
}

_DECISION_LOCK = threading.Lock()


class ReviewStore:
    """Loads pipeline outputs and manages persistent staff decisions."""

    def __init__(self, input_dir=DEFAULT_INPUT_DIR, output_dir=DEFAULT_OUTPUT_DIR):
        self.input_dir = os.path.abspath(input_dir)
        self.output_dir = os.path.abspath(output_dir)
        self.decisions_db_path = os.path.join(self.output_dir, "decisions.db")
        self._init_decisions_db()

    def _get_db_connection(self):
        conn = sqlite3.connect(self.decisions_db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_decisions_db(self):
        """Create the SQLite staff_decisions table and migrate legacy decisions.jsonl if needed."""
        os.makedirs(self.output_dir, exist_ok=True)
        with _DECISION_LOCK:
            conn = self._get_db_connection()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS staff_decisions (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        application_id TEXT NOT NULL,
                        decision TEXT NOT NULL,
                        reason TEXT NOT NULL DEFAULT '',
                        induction_datetime TEXT NOT NULL DEFAULT '',
                        timestamp TEXT NOT NULL,
                        staff_id TEXT NOT NULL DEFAULT 'staff'
                    )
                    """
                )
                legacy_jsonl = os.path.join(self.output_dir, "decisions.jsonl")
                existing_count = conn.execute("SELECT COUNT(*) FROM staff_decisions").fetchone()[0]
                if existing_count == 0 and os.path.exists(legacy_jsonl):
                    with open(legacy_jsonl, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                item = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            if item.get("application_id") and item.get("decision"):
                                conn.execute(
                                    """
                                    INSERT INTO staff_decisions (
                                        application_id, decision, reason, induction_datetime, timestamp, staff_id
                                    ) VALUES (?, ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        item.get("application_id", ""),
                                        item.get("decision", ""),
                                        item.get("reason", ""),
                                        item.get("induction_datetime", ""),
                                        item.get("timestamp", ""),
                                        item.get("staff_id", "staff"),
                                    ),
                                )
                conn.commit()
            finally:
                conn.close()

    def load_current_applications(self):
        """Read, validate, and deduplicate applications using existing Phase 1-2 modules."""
        apps_file = os.path.join(self.input_dir, "applications.jsonl")
        if not os.path.exists(apps_file):
            return []
        records, _ = read_applications(apps_file)
        valid = [r for r in records if validate_application(r["data"])[0]]
        current, _ = deduplicate_applications(valid)
        return [r["data"] for r in current]

    def load_rule_checks(self):
        """Load rule_checks.csv (application_id, area_id, check, result, detail) grouped by application."""
        path = os.path.join(self.output_dir, "rule_checks.csv")
        grouped = {}
        if not os.path.exists(path):
            return grouped

        with open(path, "r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                app_id = row.get("application_id", "")
                area_id = row.get("area_id", "")
                result = (row.get("result") or "").strip().lower()

                areas = grouped.setdefault(app_id, {})
                area = areas.setdefault(area_id, {
                    "area_id": area_id,
                    "eligible": True,
                    "checks": [],
                })
                area["checks"].append({
                    "check": row.get("check", ""),
                    "result": result,
                    "detail": row.get("detail", ""),
                })
                if result != "pass":
                    area["eligible"] = False

        return {app_id: list(areas.values()) for app_id, areas in grouped.items()}

    def load_drafts(self):
        """Load drafts.jsonl mapped by application_id."""
        path = os.path.join(self.output_dir, "drafts.jsonl")
        drafts = {}
        if not os.path.exists(path):
            return drafts

        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    draft = json.loads(line)
                    app_id = draft.get("application_id")
                    if app_id:
                        drafts[app_id] = draft
                except json.JSONDecodeError:
                    continue
        return drafts

    def load_decisions(self):
        """Load decision history from SQLite decisions.db grouped by application_id."""
        grouped = {}
        all_decisions = []
        if not os.path.exists(self.decisions_db_path):
            return grouped, all_decisions

        conn = self._get_db_connection()
        try:
            rows = conn.execute(
                """
                SELECT id, application_id, decision, reason, induction_datetime, timestamp, staff_id
                FROM staff_decisions
                ORDER BY id ASC
                """
            ).fetchall()
        finally:
            conn.close()

        for row in rows:
            entry = dict(row)
            app_id = entry["application_id"]
            grouped.setdefault(app_id, []).append(entry)
            all_decisions.append(entry)
        return grouped, all_decisions

    def get_dashboard_data(self, query="", status_filter="", area_filter=""):
        """Return summary counts and filtered application list."""
        apps = self.load_current_applications()
        decisions_by_app, _ = self.load_decisions()

        counts = {
            "total": len(apps),
            "pending": 0,
            "booked": 0,
            "needs_info": 0,
            "declined": 0,
        }
        all_areas = set()
        items = []

        q = query.strip().lower()
        for app in apps:
            app_id = app.get("application_id", "")
            applicant = app.get("applicant", {})
            name = applicant.get("name", "")
            areas = app.get("requested_areas", [])
            all_areas.update(areas)

            history = decisions_by_app.get(app_id, [])
            if history:
                latest = history[-1]
                status = VALID_DECISIONS.get(latest.get("decision"), "pending")
            else:
                status = "pending"

            counts[status] += 1

            if q and q not in app_id.lower() and q not in name.lower():
                continue
            if status_filter and status != status_filter:
                continue
            if area_filter and area_filter not in areas:
                continue

            items.append({
                "application_id": app_id,
                "applicant_name": name,
                "requested_areas": areas,
                "submitted_at": app.get("submitted_at", ""),
                "status": status,
                "decision_count": len(history),
            })

        return {
            "counts": counts,
            "areas": sorted(all_areas),
            "applications": items,
        }

    def get_application_detail(self, application_id):
        """Return full details, rule checks, AI draft, and decision history for one application."""
        apps = self.load_current_applications()
        app = next((a for a in apps if a.get("application_id") == application_id), None)
        if not app:
            return None

        rule_checks = self.load_rule_checks().get(application_id, [])
        draft = self.load_drafts().get(application_id)
        decisions_by_app, _ = self.load_decisions()
        history = decisions_by_app.get(application_id, [])
        status = VALID_DECISIONS.get(history[-1]["decision"], "pending") if history else "pending"

        return {
            "application": app,
            "rule_checks": rule_checks,
            "draft": draft,
            "decision_history": history,
            "status": status,
        }

    def record_decision(self, payload):
        """Validate and append a staff decision without modifying original data."""
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")

        app_id = str(payload.get("application_id", "")).strip()
        decision = str(payload.get("decision", "")).strip()
        reason = str(payload.get("reason", "")).strip()
        induction_dt = str(payload.get("induction_datetime", "")).strip()
        staff_id = str(payload.get("staff_id", "")).strip() or "staff"

        if not app_id:
            raise ValueError("application_id is required.")

        apps = self.load_current_applications()
        if not any(a.get("application_id") == app_id for a in apps):
            raise LookupError(f"Application {app_id} not found.")

        if decision not in VALID_DECISIONS:
            raise ValueError(
                f"Invalid decision '{decision}'. Must be one of: {', '.join(VALID_DECISIONS)}."
            )

        if decision == "decline" and not reason:
            raise ValueError("A reason is required when declining an application.")

        if decision == "request_info" and not reason:
            raise ValueError("A message or reason is required when requesting more information.")

        if decision == "book_induction" and induction_dt and not reason:
            reason = f"Induction booked for {induction_dt}"
        elif decision == "book_induction" and not reason:
            reason = "Induction booked"

        entry = {
            "application_id": app_id,
            "decision": decision,
            "reason": reason,
            "induction_datetime": induction_dt,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "staff_id": staff_id,
        }

        with _DECISION_LOCK:
            conn = self._get_db_connection()
            try:
                cur = conn.execute(
                    """
                    INSERT INTO staff_decisions (
                        application_id, decision, reason, induction_datetime, timestamp, staff_id
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry["application_id"],
                        entry["decision"],
                        entry["reason"],
                        entry["induction_datetime"],
                        entry["timestamp"],
                        entry["staff_id"],
                    ),
                )
                entry["id"] = cur.lastrowid
                conn.commit()
            finally:
                conn.close()

        return entry

    def export_decisions_csv(self):
        """Return all saved staff decisions formatted as CSV text."""
        apps = {a.get("application_id", ""): a for a in self.load_current_applications()}
        _, all_decisions = self.load_decisions()

        buf = io.StringIO()
        columns = [
            "application_id",
            "applicant_name",
            "decision",
            "reason",
            "timestamp",
            "staff_id",
        ]
        writer = csv.DictWriter(buf, fieldnames=columns)
        writer.writeheader()
        for dec in all_decisions:
            app_id = dec.get("application_id", "")
            applicant_name = apps.get(app_id, {}).get("applicant", {}).get("name", "")
            writer.writerow({
                "application_id": app_id,
                "applicant_name": applicant_name,
                "decision": dec.get("decision", ""),
                "reason": dec.get("reason", ""),
                "timestamp": dec.get("timestamp", ""),
                "staff_id": dec.get("staff_id", ""),
            })
        return buf.getvalue()


def make_handler(store, frontend_dist=DEFAULT_FRONTEND_DIST):
    """Create an HTTP request handler bound to a ReviewStore instance with CORS."""

    class ReviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_cors_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def _send_json(self, status, data):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_cors_headers()
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self._send_cors_headers()
            self.end_headers()

        def do_GET(self):
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/api/health":
                self._send_json(200, {"status": "ok"})
                return

            if path == "/api/applications":
                params = parse_qs(parsed.query)
                data = store.get_dashboard_data(
                    query=params.get("q", [""])[0],
                    status_filter=params.get("status", [""])[0],
                    area_filter=params.get("area", [""])[0],
                )
                self._send_json(200, data)
                return

            if path.startswith("/api/applications/"):
                app_id = unquote(path[len("/api/applications/"):]).strip("/")
                detail = store.get_application_detail(app_id)
                if not detail:
                    self._send_json(404, {"error": f"Application {app_id} not found"})
                    return
                self._send_json(200, detail)
                return

            if path == "/api/decisions/export":
                csv_text = store.export_decisions_csv().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="decisions.csv"')
                self.send_header("Content-Length", str(len(csv_text)))
                self._send_cors_headers()
                self.end_headers()
                self.wfile.write(csv_text)
                return

            # Serve built React frontend if available
            if os.path.isdir(frontend_dist):
                rel_path = "index.html" if path in ("/", "") else path.lstrip("/")
                file_path = os.path.normpath(os.path.join(frontend_dist, rel_path))
                if not file_path.startswith(os.path.normpath(frontend_dist)) or not os.path.isfile(file_path):
                    file_path = os.path.join(frontend_dist, "index.html")
                if os.path.isfile(file_path):
                    ctype, _ = mimetypes.guess_type(file_path)
                    with open(file_path, "rb") as f:
                        body = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", ctype or "application/octet-stream")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

            self._send_json(404, {"error": "Not found"})

        def do_POST(self):
            if urlparse(self.path).path != "/api/decisions":
                self._send_json(404, {"error": "Not found"})
                return

            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length).decode("utf-8")
                payload = json.loads(raw) if raw else {}
                entry = store.record_decision(payload)
                self._send_json(201, {"decision": entry})
            except LookupError as err:
                self._send_json(404, {"error": str(err)})
            except (ValueError, json.JSONDecodeError) as err:
                self._send_json(400, {"error": str(err)})
            except sqlite3.Error:
                self._send_json(500, {"error": "Database error while saving decision."})

    return ReviewHandler


def create_server(
    host="0.0.0.0",
    port=8000,
    input_dir=DEFAULT_INPUT_DIR,
    output_dir=DEFAULT_OUTPUT_DIR,
    frontend_dist=DEFAULT_FRONTEND_DIST,
):
    """Create the ThreadingHTTPServer for the staff review app."""
    store = ReviewStore(input_dir=input_dir, output_dir=output_dir)
    handler = make_handler(store, frontend_dist=frontend_dist)
    return ThreadingHTTPServer((host, port), handler)


def main():
    parser = argparse.ArgumentParser(description="CMT Staff Review Web Application")
    parser.add_argument(
        "--input",
        default=DEFAULT_INPUT_DIR,
        help="Input data directory"
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT_DIR,
        help="Pipeline output directory"
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8000")),
        help="Port to listen on"
    )

    args = parser.parse_args()

    server = create_server(
        host="0.0.0.0",
        port=args.port,
        input_dir=args.input,
        output_dir=args.output
    )

    print(f"Staff Review Dashboard running on port {args.port}")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server.")
        server.server_close()


if __name__ == "__main__":
    main()

