# AI-Powered Issue Tracker: Smart Bug Reporter

A dependency-free full-stack demo that shows a frontend, backend REST API, SQLite database, and AI-style issue triage.

## Features

- Submit bug reports from a web form.
- Backend summarizes each report and classifies severity as Low, Medium, or High.
- Reports are persisted in `issues.db` using SQLite.
- Dashboard tracks totals, high-severity items, and issue status.
- Optional OpenAI integration when `OPENAI_API_KEY` is configured; otherwise the app uses deterministic local triage.

## Run

```powershell
python server.py
```

Open:

```text
http://127.0.0.1:8000
```

## REST API

- `GET /api/issues` lists reports.
- `POST /api/issues` creates a report with `title`, `description`, and optional `reporter`.
- `PATCH /api/issues/{id}` updates status to `Open`, `In Progress`, or `Resolved`.
- `GET /api/stats` returns dashboard counters.

## Optional OpenAI Mode

Set an API key before starting the server:

```powershell
$env:OPENAI_API_KEY="your-api-key"
python server.py
```

The app falls back to local analysis if the API is unavailable.
