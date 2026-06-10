# epub-alt-text-api

Standalone FastAPI service that accepts an EPUB (or a ZIP of EPUBs), extracts images with their surrounding text context, uploads the images to S3, generates short + long alt text via OpenAI Vision, and returns Excel reports.

---

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/health` | Liveness probe |
| `POST` | `/api/v1/generate` | Submit an `.epub` or `.zip` – returns `job_id` |
| `GET` | `/api/v1/jobs/{job_id}` | Poll job status (`queued` / `processing` / `done` / `error`) |
| `GET` | `/api/v1/jobs/{job_id}/download` | Download the Excel (single EPUB) or ZIP of Excels (multiple) |

Interactive docs at **`/docs`**.

---

## Quick start

```bash
cp .env.example .env
# Fill in OPENAI_API_KEY and AWS credentials

pip install -r requirements.txt
python run.py
```

### Docker

```bash
docker compose up --build
```

---

## Pipeline (per EPUB)

```
Upload (.epub or .zip)
  └── extract EPUBs from ZIP (if needed)
       └── for each EPUB:
            1. Unzip EPUB → temp dir
            2. Detect language from OPF metadata
            3. Walk XHTML spine → collect images + surrounding context
               (skip images that already have descriptive alt text)
            4. Upload images to S3  →  {epub_name}/images/{file}
            5. Generate alt text (parallel, up to ALT_TEXT_WORKERS):
               a. Short (25-30 words) via OpenAI Vision
               b. Long  (≤110 words)  via OpenAI Vision
               c. Self-review pass (enforces guidelines, word limits, language)
            6. Build Excel report  →  {epub_name}_alt_text.xlsx
            7. Upload Excel to S3  →  {epub_name}/reports/{file}
  └── return single .xlsx or .zip of .xlsx files
```

---

## Environment variables

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | – | **Required** |
| `MODEL_NAME` | `gpt-4o-mini` | Vision model for draft generation |
| `REVIEW_MODEL_NAME` | `gpt-4o-mini` | Model for self-review pass |
| `ALT_TEXT_WORKERS` | `16` | Max concurrent OpenAI calls |
| `S3_BUCKET` | `monk-insights` | Target S3 bucket |
| `AWS_ACCESS_KEY_ID` | – | AWS credentials (or use instance role) |
| `AWS_SECRET_ACCESS_KEY` | – | AWS credentials |
| `AWS_REGION` | `us-east-1` | AWS region |
| `PORT` | `8080` | Server port |
| `HOST` | `0.0.0.0` | Server host |

S3 upload is silently skipped when AWS credentials are absent.
