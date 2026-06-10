"""Configuration for epub-alt-text-api"""
import os
from pathlib import Path

# Directories
BASE_DIR = Path(__file__).parent.parent
UPLOADS_DIR = BASE_DIR / "uploads"
OUTPUT_DIR = BASE_DIR / "outputs"
TEMP_DIR = BASE_DIR / "temp"

for d in (UPLOADS_DIR, OUTPUT_DIR, TEMP_DIR):
    d.mkdir(exist_ok=True)

# File upload limits
MAX_UPLOAD_SIZE = 500 * 1024 * 1024  # 500 MB

# OpenAI
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
MODEL_NAME: str = os.getenv("MODEL_NAME", "gpt-4o-mini")
REVIEW_MODEL_NAME: str = os.getenv("REVIEW_MODEL_NAME", "gpt-4o-mini")
ALT_TEXT_WORKERS: int = max(1, int(os.getenv("ALT_TEXT_WORKERS", "16")))

# Alt text word limits
SHORT_MIN = 25
SHORT_MAX = 30
LONG_MAX = 110

# AWS S3
S3_BUCKET: str = os.getenv("S3_BUCKET", "monk-insights")
AWS_ACCESS_KEY_ID: str = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY: str = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_REGION: str = os.getenv("AWS_REGION", "us-east-1")

# Server
PORT: int = int(os.getenv("PORT", "8080"))
HOST: str = os.getenv("HOST", "0.0.0.0")

# ---------------------------------------------------------------------------
# Mutable runtime config — can be updated via the /api/v1/config endpoints
# without restarting the container.
# ---------------------------------------------------------------------------
runtime_config: dict = {
    "generation_model": MODEL_NAME,
    "review_model": REVIEW_MODEL_NAME,
    "alt_workers": ALT_TEXT_WORKERS,
    "short_min_words": SHORT_MIN,
    "short_max_words": SHORT_MAX,
    "long_max_words": LONG_MAX,
    "s3_bucket": S3_BUCKET,
    "aws_region": AWS_REGION,
}
