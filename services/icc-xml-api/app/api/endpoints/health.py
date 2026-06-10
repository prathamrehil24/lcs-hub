"""
Health Check Endpoints

Provides health check and service status endpoints for monitoring
and load balancer integration.
"""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter()


class HealthResponse(BaseModel):
    """Health check response model."""
    
    status: str
    timestamp: datetime
    version: str
    environment: str


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """
    Health check endpoint.
    
    Returns service health status and metadata.
    Used by load balancers and monitoring systems.
    """
    return HealthResponse(
        status="healthy",
        timestamp=datetime.utcnow(),
        version="1.0.0",
        environment=settings.environment,
    )


@router.get("/ready")
async def readiness_check():
    """
    Readiness check endpoint.
    
    Returns whether service is ready to accept requests.
    Can be extended to check database connections, external services, etc.
    """
    # TODO: Add checks for:
    # - OpenAI API connectivity (if API key is set)
    # - File system access (uploads, outputs directories)
    # - Schema files availability (if validation is enabled)
    
    return {
        "ready": True,
        "timestamp": datetime.utcnow().isoformat(),
    }
