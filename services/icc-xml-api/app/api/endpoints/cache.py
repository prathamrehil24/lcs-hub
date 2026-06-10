"""
Cache Management API Endpoints

Provides REST API for managing classification cache.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional, Dict, Any

from app.utils.classification_cache import get_classification_cache
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/cache", tags=["Cache Management"])


class CacheStatsResponse(BaseModel):
    """Cache statistics response."""
    total_cached: int
    total_cost_saved: float
    cache_directory: str
    oldest_cache: Optional[str] = None
    newest_cache: Optional[str] = None


class CachedFileInfo(BaseModel):
    """Cached file information."""
    cache_key: str
    file_name: str
    original_file: str
    cached_at: str
    total_tokens: int
    total_cost: float
    api_calls: int
    elements_classified: int


class CacheListResponse(BaseModel):
    """List of cached files."""
    total: int
    files: List[CachedFileInfo]


class CacheDeleteResponse(BaseModel):
    """Cache deletion response."""
    success: bool
    message: str
    cache_key: Optional[str] = None


@router.get("/stats", response_model=CacheStatsResponse)
async def get_cache_stats():
    """
    Get classification cache statistics.
    
    Returns overall cache statistics including total files cached,
    cost saved, and cache directory location.
    """
    try:
        cache = get_classification_cache()
        stats = cache.get_stats()
        
        return CacheStatsResponse(
            total_cached=stats["total_cached"],
            total_cost_saved=stats["total_cost_saved"],
            cache_directory=stats["cache_directory"],
            oldest_cache=stats.get("oldest_cache"),
            newest_cache=stats.get("newest_cache"),
        )
    except Exception as e:
        logger.error(f"Failed to get cache stats: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/list", response_model=CacheListResponse)
async def list_cached_files():
    """
    List all cached classification files.
    
    Returns a list of all files currently in the classification cache
    with their metadata and statistics.
    """
    try:
        cache = get_classification_cache()
        cached_files = cache.list_cached()
        
        files = []
        for file_info in cached_files:
            classification_stats = file_info.get("classification_stats", {})
            
            files.append(CachedFileInfo(
                cache_key=file_info.get("cache_key", ""),
                file_name=file_info.get("file_name", ""),
                original_file=file_info.get("original_file", ""),
                cached_at=file_info.get("cached_at", ""),
                total_tokens=classification_stats.get("total_tokens_used", 0),
                total_cost=classification_stats.get("total_cost", 0.0),
                api_calls=classification_stats.get("total_api_calls", 0),
                elements_classified=classification_stats.get("elements_classified", 0),
            ))
        
        return CacheListResponse(
            total=len(files),
            files=files,
        )
    except Exception as e:
        logger.error(f"Failed to list cached files: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/get/{cache_key}")
async def get_cached_file(cache_key: str):
    """
    Get details of a specific cached file.
    
    Args:
        cache_key: Full cache key (SHA256 hash) or first 12 characters
    
    Returns:
        Detailed metadata for the cached file
    """
    try:
        cache = get_classification_cache()
        
        # If short key provided, find full key
        if len(cache_key) < 64:
            cached_files = cache.list_cached()
            matching = [f for f in cached_files if f["cache_key"].startswith(cache_key)]
            
            if not matching:
                raise HTTPException(
                    status_code=404,
                    detail=f"No cache found with key starting with: {cache_key}"
                )
            if len(matching) > 1:
                raise HTTPException(
                    status_code=400,
                    detail=f"Ambiguous key: {len(matching)} caches start with {cache_key}"
                )
            
            cache_key = matching[0]["cache_key"]
        
        cached_data = cache.load(cache_key)
        
        if not cached_data:
            raise HTTPException(
                status_code=404,
                detail=f"Cache not found: {cache_key}"
            )
        
        # Return metadata only (don't serialize the full CI tree)
        return {
            "cache_key": cache_key,
            "metadata": cached_data["metadata"],
            "source_metadata": cached_data["source_metadata"],
            "classification_stats": cached_data["classification_stats"],
            "message": "Full classified tree available but not serialized in API response"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get cached file: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/delete/{cache_key}", response_model=CacheDeleteResponse)
async def delete_cached_file(cache_key: str):
    """
    Delete a specific cached file.
    
    Use this when classification was incorrect and you want to force
    fresh classification on next upload.
    
    Args:
        cache_key: Full cache key (SHA256 hash) or first 12 characters
    
    Returns:
        Deletion result
    """
    try:
        cache = get_classification_cache()
        
        # If short key provided, find full key
        if len(cache_key) < 64:
            cached_files = cache.list_cached()
            matching = [f for f in cached_files if f["cache_key"].startswith(cache_key)]
            
            if not matching:
                raise HTTPException(
                    status_code=404,
                    detail=f"No cache found with key starting with: {cache_key}"
                )
            if len(matching) > 1:
                raise HTTPException(
                    status_code=400,
                    detail=f"Ambiguous key: {len(matching)} caches start with {cache_key}. Use full key."
                )
            
            cache_key = matching[0]["cache_key"]
        
        success = cache.delete(cache_key)
        
        if success:
            logger.info(f"Deleted cache: {cache_key[:12]}...")
            return CacheDeleteResponse(
                success=True,
                message=f"Cache deleted successfully",
                cache_key=cache_key,
            )
        else:
            raise HTTPException(
                status_code=404,
                detail=f"Cache not found: {cache_key}"
            )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to delete cache: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/clear", response_model=CacheDeleteResponse)
async def clear_all_cache():
    """
    Clear ALL cached classifications.
    
    ⚠️ WARNING: This will delete all cached data and you'll need to
    re-run AI classification for all files.
    
    Returns:
        Deletion result with count of files deleted
    """
    try:
        cache = get_classification_cache()
        cached_files = cache.list_cached()
        
        deleted_count = 0
        failed_count = 0
        
        for file_info in cached_files:
            cache_key = file_info["cache_key"]
            if cache.delete(cache_key):
                deleted_count += 1
            else:
                failed_count += 1
        
        logger.warning(f"Cleared all cache: {deleted_count} files deleted, {failed_count} failed")
        
        return CacheDeleteResponse(
            success=True,
            message=f"Deleted {deleted_count} cached files ({failed_count} failures)",
        )
        
    except Exception as e:
        logger.error(f"Failed to clear cache: {e}")
        raise HTTPException(status_code=500, detail=str(e))
