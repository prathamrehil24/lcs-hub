# PDF Alt Text API

FastAPI wrapper around the PDF alt text generation pipeline.

## Project layout

```
pdf-alt-text-api/
├── main.py                   # App entry point & router registration
├── routers/
│   ├── config.py             # GET/PUT endpoints for all runtime settings
│   ├── process.py            # POST endpoints to submit generation jobs
│   └── jobs.py               # GET endpoints to monitor jobs & download results
├── models/
│   ├── config.py             # Pydantic models for configuration
│   ├── job.py                # Job status / detail models
│   └── response.py           # Generic response models
├── services/
│   ├── config_store.py       # In-memory config singleton
│   ├── job_store.py          # In-memory job registry
│   └── alt_text_service.py   # Calls the parent project pipeline
├── requirements.txt
└── .env.example
```

## Setup

```bash
# 1. Install dependencies (from the api folder)
pip install -r requirements.txt

# 2. Copy and fill in the env file
cp .env.example .env
# Edit .env and set OPENAI_API_KEY

# 3. Start the server (from inside pdf-alt-text-api/)
uvicorn main:app --reload --port 8000
```

> The API automatically adds the parent project directory (`pdf_alr_v2/`) to
> `sys.path`, so `pdf_altify`, `bilingual_altify`, `prompts`, etc. are
> importable without any extra installation steps.

## Interactive docs

| URL | Description |
|-----|-------------|
| `http://localhost:8000/docs` | Swagger UI |
| `http://localhost:8000/redoc` | ReDoc |

---

## API Overview

### Configuration  `GET/PUT /config/...`

| Endpoint | Description |
|----------|-------------|
| `GET /config/` | Full configuration |
| `GET/PUT /config/model` | OpenAI model names + retry settings |
| `GET/PUT /config/length` | Word / character limits for short & long alt text |
| `GET/PUT /config/processing` | Language, worker count, thumbnail size |
| `GET/PUT /config/prompts` | Override core guidelines, symbol rules, etc. |
| `DELETE /config/prompts` | Reset all prompts to built-in defaults |
| `GET/PUT /config/s3` | S3 bucket + region + worker count |

### Processing  `POST /process/...`

| Endpoint | Description |
|----------|-------------|
| `POST /process/standard` | Upload PDF + images → English short+long alt text |
| `POST /process/bilingual` | Upload images (+ optional PDF) → Italian+English alt text |
| `POST /process/s3-batch` | Trigger S3 batch job (modes: `batch`, `book`, `single`) |

### Jobs  `GET /jobs/...`

| Endpoint | Description |
|----------|-------------|
| `GET /jobs/` | List all jobs (filterable by status / type) |
| `GET /jobs/{job_id}` | Job details + logs |
| `GET /jobs/{job_id}/download/excel` | Download Excel report |
| `GET /jobs/{job_id}/download/json` | Download raw JSON alt texts |

---

## Example: process a chapter

```bash
# Submit a job
curl -X POST http://localhost:8000/process/standard \
  -F "pdf=@./Chapter1.pdf" \
  -F "images=@./images/page_001_fig01.png" \
  -F "images=@./images/page_003_fig02.png" \
  -F "chapter_name=Chapter 1"

# Returns {"job_id": "abc-123", "status": "pending", ...}

# Poll until completed
curl http://localhost:8000/jobs/abc-123

# Download the Excel report
curl -O http://localhost:8000/jobs/abc-123/download/excel
```

## Example: change the generation model

```bash
curl -X PUT http://localhost:8000/config/model \
  -H "Content-Type: application/json" \
  -d '{"generation_model": "gpt-4o", "review_model": "gpt-4o", "translation_model": "gpt-4o-mini", "max_retries": 5, "initial_backoff": 2.0}'
```

## Example: override a prompt

```bash
curl -X PUT http://localhost:8000/config/prompts \
  -H "Content-Type: application/json" \
  -d '{"core_guidelines": "Your custom guidelines here…", "symbol_rules": null, "word_substitution_rules": null, "formatting_rules": null}'
```
