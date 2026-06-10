"""
epub-alt-text-api – FastAPI entry point
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes.alttext import router as alttext_router

app = FastAPI(
    title="EPUB Alt Text API",
    description=(
        "Accept a single EPUB or a ZIP of EPUBs, extract images with context, "
        "upload them to S3, generate short & long alt text via OpenAI Vision, "
        "and produce Excel reports."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(alttext_router)


@app.get("/")
async def root():
    return {"service": "epub-alt-text-api", "docs": "/docs"}
