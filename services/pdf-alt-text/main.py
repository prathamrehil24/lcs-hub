"""
PDF Alt Text API — FastAPI application entry point.
"""
import sys
import os
from pathlib import Path

# ──────────────────────────────────────────────────────────────────────────────
# Ensure the parent project is importable (pdf_altify, bilingual_altify, prompts, …)
# ──────────────────────────────────────────────────────────────────────────────
_PARENT_DIR = str(Path(__file__).resolve().parent.parent)
if _PARENT_DIR not in sys.path:
    sys.path.insert(0, _PARENT_DIR)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers import config, process, jobs

app = FastAPI(
    title="PDF Alt Text API",
    description=(
        "REST API for generating AI-powered alt text for images extracted from PDF documents.\n\n"
        "## Features\n"
        "- **Standard pipeline** — English short + long alt text with review pass\n"
        "- **Bilingual pipeline** — Italian *and* English alt text (short + long each)\n"
        "- **S3 batch processing** — process entire book/chapter libraries from S3\n"
        "- **Runtime configuration** — update model, prompts, length constraints, and more "
        "without restarting the server\n\n"
        "## Quick Start\n"
        "1. Set `OPENAI_API_KEY` in your environment (or `.env` file).\n"
        "2. `POST /process/standard` with a PDF + images to kick off a job.\n"
        "3. Poll `GET /jobs/{job_id}` until `status == completed`.\n"
        "4. Download results from `GET /jobs/{job_id}/download/excel`.\n"
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# ──────────────────────────────────────────────────────────────────────────────
# CORS  (adjust origins for production)
# ──────────────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "*").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ──────────────────────────────────────────────────────────────────────────────
# Routers
# ──────────────────────────────────────────────────────────────────────────────
app.include_router(config.router)
app.include_router(process.router)
app.include_router(jobs.router)


@app.get("/", tags=["Health"], summary="Health check")
def root():
    return {"status": "ok", "service": "PDF Alt Text API"}


@app.get("/health", tags=["Health"], summary="Detailed health check")
def health():
    import importlib
    checks = {}
    for mod in ["openai", "fitz", "openpyxl", "PIL", "dotenv"]:
        try:
            importlib.import_module(mod)
            checks[mod] = "ok"
        except ImportError:
            checks[mod] = "missing"
    return {"status": "ok", "dependencies": checks}
