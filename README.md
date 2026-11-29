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

## 🚀 Deploying to Render

The repository includes a production Dockerfile and a Render Blueprint. The image installs Pango, HarfBuzz, Fontconfig, and fonts, so WeasyPrint produces real text-based PDFs with selectable text and clickable links.

1. Push the repository to GitHub.
2. In Render, choose **New + → Blueprint** and connect the repository.
3. Enter `GEMINI_API_KEY` and `DB_SEED_KEY` when prompted.
4. Apply the Blueprint. The service builds from `Dockerfile`, runs on a Starter instance, and mounts a 1 GB disk at `/app/data`.
5. Keep the service at **one instance**. SQLite plus a Render disk is single-instance.

`render.yaml` generates `SECRET_KEY`, sets `SQLITE_DB_PATH=/app/data/resumer.db`, and configures the health check at `/health`.

### Database seeding

`deploy/resumer.db.enc` is an encrypted snapshot of the local `resumer.db`. It is committed encrypted because the repository is public and the database contains real accounts and password hashes.

On first boot, `scripts/docker-entrypoint.sh` decrypts the snapshot into the disk only when `/app/data/resumer.db` does not exist. Restarts and redeploys reuse the disk and never overwrite it.

- Keep `DB_SEED_KEY` in a password manager. Without it, a fresh disk starts with an empty database.
- To refresh the seed after local data changes, run `./scripts/build_db_seed.sh`, commit `deploy/resumer.db.enc`, and deploy with `DB_SEED_FORCE=true` once. The flag overwrites the disk database, so remove it afterward.
- Never commit the plaintext `resumer.db` or `.db_seed_key`.

If you use the free plan instead, remove the `disk` block. PDFs still work, but the SQLite database resets whenever the service restarts.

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
scripts/                Docker entrypoint, database seed builder, Turso import
deploy/                 Encrypted SQLite seed restored on first Render boot
```

## 📝 Notes

- WeasyPrint requires Pango and system fonts; the Dockerfile installs them for a reproducible Linux environment.
- Local SQLite + WeasyPrint is not compatible with Vercel serverless. Use a host with a persistent disk if you deploy.
- `render.yaml` runs the Docker image with a disk and seeds the database on first boot. See the Render section above.

## 🤝 Contributing

Pull requests are welcome. Please keep changes small and include a short description of what you changed and why.
