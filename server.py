from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DB_PATH = BASE_DIR / "issues.db"


SEVERITY_KEYWORDS = {
    "High": [
        "crash",
        "data loss",
        "security",
        "breach",
        "payment",
        "production",
        "down",
        "blocked",
        "cannot login",
        "corrupt",
        "outage",
    ],
    "Medium": [
        "error",
        "failed",
        "slow",
        "timeout",
        "broken",
        "incorrect",
        "not saving",
        "missing",
        "freeze",
    ],
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                reporter TEXT NOT NULL,
                summary TEXT NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def row_to_issue(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "reporter": row["reporter"],
        "summary": row["summary"],
        "severity": row["severity"],
        "status": row["status"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def compact_summary(title: str, description: str) -> str:
    text = re.sub(r"\s+", " ", f"{title}. {description}").strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    summary = " ".join(sentences[:2]).strip()
    if len(summary) > 180:
        summary = summary[:177].rsplit(" ", 1)[0] + "..."
    return summary or "Bug report submitted without enough detail to summarize."


def heuristic_analysis(title: str, description: str) -> dict[str, str]:
    text = f"{title} {description}".lower()
    severity = "Low"
    for candidate, keywords in SEVERITY_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            severity = candidate
            break
    return {"summary": compact_summary(title, description), "severity": severity}


def openai_analysis(title: str, description: str) -> dict[str, str] | None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None

    payload = {
        "model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        "messages": [
            {
                "role": "system",
                "content": (
                    "You triage software bug reports. Return strict JSON with "
                    "summary and severity. severity must be Low, Medium, or High."
                ),
            },
            {
                "role": "user",
                "content": json.dumps({"title": title, "description": description}),
            },
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.loads(response.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        analysis = json.loads(content)
        severity = analysis.get("severity", "Low")
        if severity not in {"Low", "Medium", "High"}:
            severity = "Low"
        return {
            "summary": str(analysis.get("summary") or compact_summary(title, description)),
            "severity": severity,
        }
    except (KeyError, json.JSONDecodeError, TimeoutError, urllib.error.URLError):
        return None


def analyze_issue(title: str, description: str) -> dict[str, str]:
    return openai_analysis(title, description) or heuristic_analysis(title, description)


class IssueHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def end_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/api/issues":
            self.send_json(self.list_issues())
            return
        if self.path == "/api/stats":
            self.send_json(self.stats())
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path != "/api/issues":
            self.send_error(404, "Route not found")
            return

        payload = self.read_json()
        title = str(payload.get("title", "")).strip()
        description = str(payload.get("description", "")).strip()
        reporter = str(payload.get("reporter", "")).strip() or "Anonymous"

        if not title or not description:
            self.send_json({"error": "Title and description are required."}, status=400)
            return

        analysis = analyze_issue(title, description)
        now = utc_now()
        with connect_db() as conn:
            cursor = conn.execute(
                """
                INSERT INTO issues
                    (title, description, reporter, summary, severity, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'Open', ?, ?)
                """,
                (title, description, reporter, analysis["summary"], analysis["severity"], now, now),
            )
            issue = conn.execute(
                "SELECT * FROM issues WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        self.send_json(row_to_issue(issue), status=201)

    def do_PATCH(self) -> None:
        match = re.fullmatch(r"/api/issues/(\d+)", self.path)
        if not match:
            self.send_error(404, "Route not found")
            return

        payload = self.read_json()
        status = str(payload.get("status", "")).strip()
        if status not in {"Open", "In Progress", "Resolved"}:
            self.send_json({"error": "Status must be Open, In Progress, or Resolved."}, status=400)
            return

        issue_id = int(match.group(1))
        with connect_db() as conn:
            conn.execute(
                "UPDATE issues SET status = ?, updated_at = ? WHERE id = ?",
                (status, utc_now(), issue_id),
            )
            issue = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()

        if not issue:
            self.send_json({"error": "Issue not found."}, status=404)
            return
        self.send_json(row_to_issue(issue))

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            data = json.loads(body)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {}

    def send_json(self, payload: dict[str, Any] | list[dict[str, Any]], status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def list_issues(self) -> list[dict[str, Any]]:
        with connect_db() as conn:
            rows = conn.execute("SELECT * FROM issues ORDER BY id DESC").fetchall()
        return [row_to_issue(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        issues = self.list_issues()
        return {
            "total": len(issues),
            "open": sum(issue["status"] == "Open" for issue in issues),
            "inProgress": sum(issue["status"] == "In Progress" for issue in issues),
            "resolved": sum(issue["status"] == "Resolved" for issue in issues),
            "high": sum(issue["severity"] == "High" for issue in issues),
        }


def main() -> None:
    init_db()
    port = int(os.getenv("PORT", "8000"))
    server = ThreadingHTTPServer(("127.0.0.1", port), IssueHandler)
    print(f"Smart Bug Reporter running at http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
