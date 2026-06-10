"""
Classification Cache Manager

Caches AI classification results to avoid re-running expensive AI API calls.
Saves classified CI trees to disk for reuse in future conversions.

This is critical for cost optimization:
- AI classification costs ~$0.01-$0.20 per file
- If transformer/validator fails, we don't lose the classification
- Same file can be reprocessed without re-classifying
"""

import json
import hashlib
import pickle
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime

from app.core.logging import get_logger
from app.models import CINode

logger = get_logger(__name__)


class ClassificationCache:
    """
    Manages caching of AI classification results.
    
    Cache structure:
    backend/cache/classifications/
        {file_hash}/
            metadata.json          - File info, timestamp, stats
            classified_tree.pkl    - Pickled classified CI tree
            source_metadata.json   - Original XML metadata
    """
    
    def __init__(self, cache_dir: Optional[Path] = None):
        """
        Initialize classification cache.
        
        Args:
            cache_dir: Directory for cache storage (defaults to cache/classifications/)
        """
        # Use relative path from current directory (works when running from backend/ dir)
        self.cache_dir = cache_dir or Path("cache/classifications")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"Classification cache initialized: {self.cache_dir.absolute()}")
    
    def _compute_file_hash(self, file_path: str) -> str:
        """
        Compute SHA256 hash of file content.
        
        Args:
            file_path: Path to file
            
        Returns:
            Hex digest of file hash
        """
        sha256 = hashlib.sha256()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                sha256.update(chunk)
        return sha256.hexdigest()
    
    def get_cache_key(self, file_path: str) -> str:
        """
        Get cache key for a file.
        
        Args:
            file_path: Path to XML file
            
        Returns:
            Cache key (file hash)
        """
        return self._compute_file_hash(file_path)
    
    def exists(self, cache_key: str) -> bool:
        """
        Check if cached classification exists.
        
        Args:
            cache_key: Cache key (file hash)
            
        Returns:
            True if cache exists
        """
        cache_path = self.cache_dir / cache_key
        tree_file = cache_path / "classified_tree.pkl"
        metadata_file = cache_path / "metadata.json"
        
        exists = tree_file.exists() and metadata_file.exists()
        
        if exists:
            logger.info(f"✓ Cache hit for {cache_key[:12]}...")
        else:
            logger.info(f"✗ Cache miss for {cache_key[:12]}...")
        
        return exists
    
    def save(
        self,
        file_path: str,
        classified_tree: CINode,
        source_metadata: Dict[str, Any],
        classification_stats: Dict[str, Any]
    ) -> str:
        """
        Save classified tree to cache.
        
        Args:
            file_path: Original XML file path
            classified_tree: Classified CI tree
            source_metadata: Metadata from XML source
            classification_stats: Statistics from classification
            
        Returns:
            Cache key
        """
        cache_key = self.get_cache_key(file_path)
        cache_path = self.cache_dir / cache_key
        cache_path.mkdir(parents=True, exist_ok=True)
        
        # Save classified tree (pickle for Python object preservation)
        tree_file = cache_path / "classified_tree.pkl"
        with open(tree_file, 'wb') as f:
            pickle.dump(classified_tree, f, protocol=pickle.HIGHEST_PROTOCOL)
        
        # Save metadata
        metadata = {
            "cache_key": cache_key,
            "original_file": str(file_path),
            "file_name": Path(file_path).name,
            "cached_at": datetime.utcnow().isoformat(),
            "source_metadata": source_metadata,
            "classification_stats": classification_stats,
            "cache_version": "1.0"
        }
        
        metadata_file = cache_path / "metadata.json"
        with open(metadata_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        # Save source metadata separately for quick access
        source_file = cache_path / "source_metadata.json"
        with open(source_file, 'w') as f:
            json.dump(source_metadata, f, indent=2)
        
        logger.info(
            f"💾 Cached classification for {Path(file_path).name} "
            f"(key: {cache_key[:12]}...)"
        )
        logger.info(f"   Cache location: {cache_path}")
        logger.info(f"   Classification stats: {classification_stats}")
        
        return cache_key
    
    def load(self, cache_key: str) -> Optional[Dict[str, Any]]:
        """
        Load classified tree from cache.
        
        Args:
            cache_key: Cache key (file hash)
            
        Returns:
            Dictionary with:
                - classified_tree: CINode
                - metadata: Dict[str, Any]
                - source_metadata: Dict[str, Any]
            Or None if cache doesn't exist
        """
        cache_path = self.cache_dir / cache_key
        tree_file = cache_path / "classified_tree.pkl"
        metadata_file = cache_path / "metadata.json"
        
        if not tree_file.exists() or not metadata_file.exists():
            # Cache miss is normal first-run behaviour; do not pollute WARN logs.
            logger.debug(f"Cache not found for key: {cache_key[:12]}...")
            return None
        
        try:
            # Load classified tree
            with open(tree_file, 'rb') as f:
                classified_tree = pickle.load(f)
            
            # Load metadata
            with open(metadata_file, 'r') as f:
                metadata = json.load(f)
            
            logger.info(
                f"📂 Loaded cached classification for {metadata['file_name']} "
                f"(cached {metadata['cached_at']})"
            )
            logger.info(f"   Saved cost: ${metadata['classification_stats'].get('total_cost', 0):.4f}")
            
            return {
                "classified_tree": classified_tree,
                "metadata": metadata,
                "source_metadata": metadata.get("source_metadata", {}),
                "classification_stats": metadata.get("classification_stats", {})
            }
            
        except Exception as e:
            logger.error(f"Failed to load cache for {cache_key[:12]}...: {e}")
            return None
    
    def load_by_file(self, file_path: str) -> Optional[Dict[str, Any]]:
        """
        Load cached classification by file path.
        
        Args:
            file_path: Path to XML file
            
        Returns:
            Cache data or None
        """
        cache_key = self.get_cache_key(file_path)
        return self.load(cache_key)
    
    def delete(self, cache_key: str) -> bool:
        """
        Delete cached classification.
        
        Args:
            cache_key: Cache key to delete
            
        Returns:
            True if deleted successfully
        """
        cache_path = self.cache_dir / cache_key
        
        if not cache_path.exists():
            logger.warning(f"Cache not found for deletion: {cache_key[:12]}...")
            return False
        
        try:
            import shutil
            shutil.rmtree(cache_path)
            logger.info(f"🗑️  Deleted cache: {cache_key[:12]}...")
            return True
        except Exception as e:
            logger.error(f"Failed to delete cache {cache_key[:12]}...: {e}")
            return False
    
    def list_cached(self) -> list[Dict[str, Any]]:
        """
        List all cached classifications.
        
        Returns:
            List of cache metadata
        """
        cached = []
        
        for cache_dir in self.cache_dir.iterdir():
            if not cache_dir.is_dir():
                continue
            
            metadata_file = cache_dir / "metadata.json"
            if metadata_file.exists():
                try:
                    with open(metadata_file, 'r') as f:
                        metadata = json.load(f)
                    cached.append(metadata)
                except Exception as e:
                    logger.warning(f"Failed to read metadata from {cache_dir}: {e}")
        
        return sorted(cached, key=lambda x: x.get('cached_at', ''), reverse=True)
    
    def get_stats(self) -> Dict[str, Any]:
        """
        Get cache statistics.
        
        Returns:
            Statistics dictionary
        """
        cached = self.list_cached()
        
        total_cost_saved = sum(
            c.get('classification_stats', {}).get('total_cost', 0)
            for c in cached
        )
        
        return {
            "total_cached": len(cached),
            "total_cost_saved": round(total_cost_saved, 4),
            "cache_directory": str(self.cache_dir),
            "oldest_cache": cached[-1]['cached_at'] if cached else None,
            "newest_cache": cached[0]['cached_at'] if cached else None
        }


# Global cache instance
classification_cache = ClassificationCache()


def get_classification_cache() -> ClassificationCache:
    """Get global classification cache instance."""
    return classification_cache
