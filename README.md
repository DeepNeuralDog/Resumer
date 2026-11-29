# Resumer

A FastAPI resume builder with ATS tailoring, versioned skill history, and server-side PDF export. The frontend is plain HTML/JS with no build step.

## ✨ Features

- Profile, summary, skills, experience, projects, education, and references management.
- ATS gap analysis and resume optimization using Google Gemini.
- Four print-ready resume templates: `basic_resume`, `modern_minimal`, `sidebar_modern`, and `compact_pro`.
- Server-side PDF generation with WeasyPrint (selectable text and clickable links).
- Local SQLite storage — no hosted database required.

## 🚀 Getting Started

### Prerequisites

1. **Install `uv`**: [https://docs.astral.sh/uv/getting-started/installation/](https://docs.astral.sh/uv/getting-started/installation/)
2. **Install Pango** (required by WeasyPrint):
   - **macOS**: `brew install pango`
   - **Debian/Ubuntu**: `sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-liberation`
   - **Windows**: follow the [WeasyPrint installation guide](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html#windows)

### Installation & Running

```bash
git clone https://github.com/DeepNeuralDog/Resumer.git
cd Resumer
uv sync
cp .env.example .env   # then edit SECRET_KEY and GEMINI_API_KEY
uv run uvicorn api.index:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Health check: `GET /health`; API docs: `/docs`.

### Configuration

| Variable | Purpose |
|---|---|
| `SQLITE_DB_PATH` | SQLite file path (default `./resumer.db`) |
| `SECRET_KEY` | JWT signing key |
| `GEMINI_API_KEY` | Google Gemini API key; ATS endpoints return 503 without it |
| `GEMINI_MODEL` | Primary model (default `gemini-3.5-flash`) |
| `GEMINI_FALLBACK_MODEL` | Retried on 429/503 (default `gemini-3.5-flash-lite`) |

The database schema is created automatically on first startup.

### Importing legacy Turso data

If you are migrating from the old Turso deployment, keep `DB_URL` and `DB_TOKEN` in `.env` and run:

```bash
uv run --with turso-serverless python scripts/import_turso_to_sqlite.py
```

The importer preserves IDs, maps legacy columns to the canonical `*_id` names, and verifies foreign keys. Use `--dry-run` to preview or `--target path/to/file.db` to import into a scratch file first.

## 📄 PDF Templates

Templates live in `html_templates/` and are selected with the `X-Template-Name` header on `POST /generate-pdf`:

- `basic_resume.html` — classic serif, single column, optional photo.
- `modern_minimal.html` — sans-serif, blue accent, two-column skills, optional round photo.
- `sidebar_modern.html` — asymmetric navy sidebar hero, contact icons, timeline, and two-column project/skill cards.
- `compact_pro.html` — teal gradient hero, numbered sections, timeline, and dense two-column cards.

If server-side rendering fails, the API returns the rendered HTML and the frontend falls back to html2pdf.js in the browser.

## 🗂️ Project Layout

```text
api/index.py            FastAPI app and lifespan startup
app/routes/             API and page routers
app/database.py         SQLite schema and CRUD (raw SQL)
app/llm.py              Gemini/Instructor ATS calls
app/config.py           Environment settings
html_templates/         Resume templates used for PDF export
frontend/               Plain HTML/JS pages
scripts/                One-off utilities (Turso import)
```

## 📝 Notes

- WeasyPrint requires Pango and system fonts; use the Dockerfile for a reproducible Linux environment.
- Local SQLite + WeasyPrint is not compatible with Vercel serverless. Use a host with a persistent disk if you deploy.
- `render.yaml` and `Dockerfile` may need updating for your chosen host.

## 🤝 Contributing

Pull requests are welcome. Please keep changes small and include a short description of what you changed and why.
