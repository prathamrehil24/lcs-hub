"""
Batch Checkpoint Manager

Saves each AI classification batch to disk immediately after it completes.
On resume, already-done batches are loaded from disk (free, no API call).
Checkpoint files are removed after the full classification cache is written.

Directory layout:
    cache/checkpoints/{file_hash}/
        batch_0000.pkl   ← List[NodeClassification] for batch 0
        batch_0001.pkl
        ...
        progress.json    ← human-readable summary
"""

import json
import pickle
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set

from app.core.logging import get_logger

logger = get_logger(__name__)

_CHECKPOINT_BASE = Path("cache/checkpoints")


class BatchCheckpointManager:
    def __init__(self, base_dir: Path = _CHECKPOINT_BASE):
        self.base_dir = base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _dir(self, key: str) -> Path:
        return self.base_dir / key

    def _batch_path(self, key: str, batch_idx: int) -> Path:
        return self._dir(key) / f"batch_{batch_idx:04d}.pkl"

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def save_batch(self, key: str, batch_idx: int, results: list) -> None:
        """Persist one batch's NodeClassification list to disk."""
        d = self._dir(key)
        d.mkdir(parents=True, exist_ok=True)
        try:
            with open(self._batch_path(key, batch_idx), "wb") as f:
                pickle.dump(results, f, protocol=pickle.HIGHEST_PROTOCOL)
            self._write_progress(key)
        except Exception as e:
            logger.warning(f"Checkpoint save failed for batch {batch_idx}: {e}")

    def _write_progress(self, key: str) -> None:
        completed = sorted(self.completed_batch_indices(key))
        progress = {
            "key": key[:16] + "...",
            "last_updated": datetime.utcnow().isoformat(),
            "completed_count": len(completed),
            "completed_batches": completed,
        }
        try:
            (self._dir(key) / "progress.json").write_text(
                json.dumps(progress, indent=2)
            )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def load_batch(self, key: str, batch_idx: int) -> Optional[list]:
        """Load one batch from checkpoint. Returns None if not saved yet."""
        path = self._batch_path(key, batch_idx)
        if not path.exists():
            return None
        try:
            with open(path, "rb") as f:
                return pickle.load(f)
        except Exception as e:
            logger.warning(f"Checkpoint load failed for batch {batch_idx}: {e}")
            return None

    def completed_batch_indices(self, key: str) -> Set[int]:
        """Return the set of batch indices already saved to disk."""
        d = self._dir(key)
        if not d.exists():
            return set()
        result = set()
        for p in d.glob("batch_*.pkl"):
            try:
                result.add(int(p.stem.split("_")[1]))
            except (ValueError, IndexError):
                pass
        return result

    def get_progress_summary(self, key: str) -> Dict:
        """Human-readable progress dict for logging / status API."""
        completed = sorted(self.completed_batch_indices(key))
        return {
            "checkpointed_batches": len(completed),
            "last_batch": max(completed) if completed else None,
        }

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def clear(self, key: str) -> None:
        """Delete all checkpoint files for this key (called after full cache save)."""
        d = self._dir(key)
        if d.exists():
            shutil.rmtree(d)
            logger.debug(f"Cleared batch checkpoints for key {key[:16]}...")

    def has_checkpoints(self, key: str) -> bool:
        return bool(self.completed_batch_indices(key))


# Module-level singleton
_manager: Optional[BatchCheckpointManager] = None


def get_batch_checkpoint_manager() -> BatchCheckpointManager:
    global _manager
    if _manager is None:
        _manager = BatchCheckpointManager()
    return _manager
