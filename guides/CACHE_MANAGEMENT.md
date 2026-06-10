# Classification Cache Management Guide

## Overview

The ICC XML Conversion system includes a **classification cache** to optimize costs and performance. Since AI classification costs ~$0.01-$0.20 per file, caching prevents re-running expensive API calls when processing the same file multiple times.

---

## Table of Contents

1. [How It Works](#how-it-works)
2. [Cache Structure](#cache-structure)
3. [Identification Method](#identification-method)
4. [Managing Cache](#managing-cache)
5. [API Endpoints](#api-endpoints)
6. [Command-Line Tools](#command-line-tools)
7. [Use Cases](#use-cases)
8. [Troubleshooting](#troubleshooting)

---

## How It Works

### Automatic Caching Flow

```
1. Upload XML file
   ↓
2. Check if file hash exists in cache
   ↓
   YES → Load cached classification (FREE!)
   NO  → Run AI classification (~$0.01-$0.20)
   ↓
3. If new classification: Save to cache
   ↓
4. Continue with transformation
```

### Cost Savings Example

**Without Cache:**
- Upload file → $0.15 classification
- Fix transformer bug
- Re-upload → $0.15 classification again
- **Total: $0.30**

**With Cache:**
- Upload file → $0.15 classification (cached)
- Fix transformer bug
- Re-upload → $0.00 (from cache!)
- **Total: $0.15 ✅ Saved $0.15**

---

## Cache Structure

### Directory Layout

```
backend/cache/classifications/
├── {SHA256_hash_1}/
│   ├── classified_tree.pkl     # Pickled Python object (CI tree)
│   ├── metadata.json            # File info, timestamp, statistics
│   └── source_metadata.json     # Original XML metadata
├── {SHA256_hash_2}/
│   ├── classified_tree.pkl
│   ├── metadata.json
│   └── source_metadata.json
└── README.md
```

### File Descriptions

**classified_tree.pkl**
- Binary pickle file containing the complete CI tree with classifications
- Includes all AI decisions: target_element, role, disp_level, etc.
- Not human-readable (Python object serialization)

**metadata.json**
```json
{
  "cache_key": "3a2f5b8c1d4e9f7a2b6c8d1e4f9a7b2c...",
  "original_file": "uploads/job123_document.xml",
  "file_name": "document.xml",
  "cached_at": "2026-05-14T19:45:15.123456",
  "source_metadata": { ... },
  "classification_stats": {
    "total_api_calls": 75,
    "total_tokens_used": 268315,
    "total_cost": 2.1901,
    "elements_classified": 1495
  },
  "cache_version": "1.0"
}
```

**source_metadata.json**
- Extracted metadata from original XML
- Document title, publication info, etc.

---

## Identification Method

### SHA256 Hash of File Content

Files are identified by **content hash**, NOT filename:

```python
def _compute_file_hash(file_path: str) -> str:
    sha256 = hashlib.sha256()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            sha256.update(chunk)  # Hash the CONTENT
    return sha256.hexdigest()
```

### Why Content-Based?

✅ **Advantages:**
- Same content = same hash (even with different filename)
- Different content = different hash (detects changes)
- No false positives
- Collision-proof (SHA256)

📋 **Examples:**

```bash
# Example 1: Same content, different names
Upload: "document.xml"        → Hash: 3a2f5b8c...
Upload: "document_backup.xml" → Hash: 3a2f5b8c... (SAME!)
Result: ✓ Cache hit

# Example 2: Different content, same name
Upload: "doc.xml" (version 1) → Hash: 3a2f5b8c...
Upload: "doc.xml" (version 2) → Hash: 7d4e1f9a... (DIFFERENT!)
Result: ✗ Cache miss

# Example 3: Identical copy
Upload: "AISC90220W2019P1.xml" → Classification runs → Cached
Fix bug, upload same file again → Cache hit! $0.00
```

---

## Managing Cache

### Method 1: Command-Line Tool (Recommended)

**Installation:**
```bash
chmod +x manage_cache.py
```

**List all cached files:**
```bash
python3 manage_cache.py list

# Output:
#    File Name                                     Key             Cost       Cached
--------------------------------------------------------------------------------
1    AISC90220W2019P1.xml                         3a2f5b8c1d4e    $  2.1901  2026-05-14
2    IBC2024.xml                                   7d4e1f9a3b5c    $  0.1547  2026-05-13
```

**List with detailed information:**
```bash
python3 manage_cache.py list --verbose

# Output shows full details for each cached file
```

**Show statistics:**
```bash
python3 manage_cache.py stats

# Output:
CLASSIFICATION CACHE STATISTICS
================================================================================

Total Cached Files: 2
Total Cost Saved: $2.3448
Cache Directory: /path/to/backend/cache/classifications
Oldest Cache: 2026-05-13T10:30:00
Newest Cache: 2026-05-14T19:45:15
```

**Delete specific cache:**
```bash
python3 manage_cache.py delete 3a2f5b8c1d4e

# Interactive confirmation:
Deleting cache:
  File: AISC90220W2019P1.xml
  Key: 3a2f5b8c1d4e...
  Cost: $2.1901

Are you sure? (y/N): y
✓ Cache deleted successfully.
```

**Clear ALL cache:**
```bash
python3 manage_cache.py clear

# Requires typing 'DELETE ALL' to confirm
⚠️  WARNING: About to delete ALL 2 cached files!
   Total cost saved: $2.3448

Type 'DELETE ALL' to confirm: DELETE ALL
✓ Deleted 2 cached files
```

---

### Method 2: REST API

**Base URL:** `http://localhost:8000/api/cache`

**List cached files:**
```bash
curl http://localhost:8000/api/cache/list | jq

# Response:
{
  "total": 2,
  "files": [
    {
      "cache_key": "3a2f5b8c1d4e9f7a...",
      "file_name": "AISC90220W2019P1.xml",
      "original_file": "uploads/...",
      "cached_at": "2026-05-14T19:45:15",
      "total_tokens": 268315,
      "total_cost": 2.1901,
      "api_calls": 75,
      "elements_classified": 1495
    }
  ]
}
```

**Get statistics:**
```bash
curl http://localhost:8000/api/cache/stats | jq

# Response:
{
  "total_cached": 2,
  "total_cost_saved": 2.3448,
  "cache_directory": "/path/to/cache",
  "oldest_cache": "2026-05-13T10:30:00",
  "newest_cache": "2026-05-14T19:45:15"
}
```

**Get specific cache details:**
```bash
curl http://localhost:8000/api/cache/get/3a2f5b8c1d4e | jq

# Returns full metadata for that cache
```

**Delete specific cache:**
```bash
curl -X DELETE http://localhost:8000/api/cache/delete/3a2f5b8c1d4e | jq

# Response:
{
  "success": true,
  "message": "Cache deleted successfully",
  "cache_key": "3a2f5b8c1d4e9f7a2b6c8d1e4f9a7b2c..."
}
```

**Clear all cache:**
```bash
curl -X DELETE http://localhost:8000/api/cache/clear | jq

# Response:
{
  "success": true,
  "message": "Deleted 2 cached files (0 failures)"
}
```

**API Documentation:**
Visit http://localhost:8000/docs#/Cache%20Management for interactive Swagger UI.

---

### Method 3: Direct File System

**List cache directories:**
```bash
ls -la backend/cache/classifications/
```

**View metadata:**
```bash
cat backend/cache/classifications/3a2f5b8c*/metadata.json | jq
```

**Delete specific cache:**
```bash
rm -rf backend/cache/classifications/3a2f5b8c1d4e9f7a2b6c8d1e4f9a7b2c*/
```

**Clear all cache:**
```bash
rm -rf backend/cache/classifications/*
```

---

## Command-Line Tools

### manage_cache.py

**Full Command Reference:**

```bash
# Help
python3 manage_cache.py --help

# List commands
python3 manage_cache.py list              # Compact view
python3 manage_cache.py list --verbose    # Detailed view
python3 manage_cache.py list -v           # Detailed view (short)

# Statistics
python3 manage_cache.py stats

# Delete operations
python3 manage_cache.py delete <key>      # Delete specific cache
python3 manage_cache.py clear             # Clear all (requires confirmation)
```

**Key Features:**
- ✅ Interactive confirmations for destructive operations
- ✅ Supports partial cache keys (first 12+ characters)
- ✅ Ambiguity detection (prompts if multiple matches)
- ✅ Human-readable output formatting
- ✅ Safe by default (requires explicit confirmation)

---

### test_classification_cache.py

**View cache demo and statistics:**
```bash
python3 test_classification_cache.py
```

**Output:**
- Cache statistics
- List of cached files
- Cost savings analysis
- Usage instructions

---

## Use Cases

### Use Case 1: Incorrect Classification Detected

**Problem:** File was classified incorrectly, you want fresh classification.

**Solution:**
```bash
# 1. List to find the file
python3 manage_cache.py list

# 2. Delete the specific cache
python3 manage_cache.py delete 3a2f5b8c

# 3. Re-upload the file
# → Fresh AI classification will run
```

---

### Use Case 2: Updated Classification Prompts

**Problem:** You improved the AI classification prompt and want to re-classify all files.

**Solution:**
```bash
# Clear all cache
python3 manage_cache.py clear

# All future uploads will use new prompts
```

---

### Use Case 3: Transformer Bug Fixed

**Problem:** Transformer failed but classification was correct.

**Solution:**
```bash
# DON'T delete cache!
# Just re-upload the file
# → Cache will be reused (free!)
```

---

### Use Case 4: Testing Different Parameters

**Problem:** Want to test transformer with different settings but same classification.

**Solution:**
```bash
# Keep cache enabled (default)
curl -X POST http://localhost:8000/api/convert \
  -F "file=@document.xml" \
  -F "use_cache=true"

# Classification is reused
# Only transformer runs with new settings
```

---

### Use Case 5: Force Fresh Classification

**Problem:** File content changed but kept same name, or want to bypass cache.

**Solution:**
```bash
# Option 1: Upload with cache disabled
curl -X POST http://localhost:8000/api/convert \
  -F "file=@document.xml" \
  -F "use_cache=false"

# Option 2: Delete cache first
python3 manage_cache.py delete <key>
# Then upload normally
```

---

## API Endpoints Reference

### GET /api/cache/stats
Get overall cache statistics.

**Response:**
```json
{
  "total_cached": 2,
  "total_cost_saved": 2.3448,
  "cache_directory": "/path/to/cache",
  "oldest_cache": "2026-05-13T10:30:00",
  "newest_cache": "2026-05-14T19:45:15"
}
```

---

### GET /api/cache/list
List all cached files.

**Response:**
```json
{
  "total": 2,
  "files": [
    {
      "cache_key": "3a2f5b8c...",
      "file_name": "document.xml",
      "cached_at": "2026-05-14T19:45:15",
      "total_tokens": 268315,
      "total_cost": 2.1901,
      "api_calls": 75,
      "elements_classified": 1495
    }
  ]
}
```

---

### GET /api/cache/get/{cache_key}
Get details of specific cached file.

**Parameters:**
- `cache_key`: Full hash or first 12+ characters

**Response:**
```json
{
  "cache_key": "3a2f5b8c1d4e...",
  "metadata": { ... },
  "source_metadata": { ... },
  "classification_stats": { ... }
}
```

---

### DELETE /api/cache/delete/{cache_key}
Delete specific cache entry.

**Parameters:**
- `cache_key`: Full hash or first 12+ characters

**Response:**
```json
{
  "success": true,
  "message": "Cache deleted successfully",
  "cache_key": "3a2f5b8c1d4e..."
}
```

---

### DELETE /api/cache/clear
Delete ALL cache entries.

⚠️ **WARNING:** This deletes all cached classifications!

**Response:**
```json
{
  "success": true,
  "message": "Deleted 2 cached files (0 failures)"
}
```

---

## Troubleshooting

### Cache Not Being Used

**Symptoms:**
- Same file uploaded twice, both times AI runs
- Logs show "Cache miss" instead of "Cache hit"

**Solutions:**

1. **Check if file content actually changed:**
   ```bash
   # Compare hashes
   sha256sum file1.xml file2.xml
   ```

2. **Verify cache directory exists:**
   ```bash
   ls -la backend/cache/classifications/
   ```

3. **Check use_cache parameter:**
   ```bash
   # Make sure use_cache=true (or omit, it's default)
   curl -X POST http://localhost:8000/api/convert \
     -F "file=@doc.xml" \
     -F "use_cache=true"
   ```

4. **Check logs:**
   ```bash
   tail -f backend/logs/app.log | grep -i cache
   ```

---

### Cache Hit But Wrong Results

**Symptoms:**
- Cache is used but classification seems wrong
- Want to force fresh classification

**Solution:**
```bash
# Delete the specific cache
python3 manage_cache.py delete <key>

# Re-upload to get fresh classification
```

---

### Permission Errors

**Symptoms:**
```
PermissionError: [Errno 13] Permission denied: 'backend/cache/classifications/...'
```

**Solution:**
```bash
# Fix directory permissions
chmod -R 755 backend/cache/
chown -R $USER backend/cache/
```

---

### Disk Space Issues

**Symptoms:**
- Cache directory very large
- Out of disk space warnings

**Solution:**
```bash
# Check cache size
du -sh backend/cache/classifications/

# Clear old cache entries
python3 manage_cache.py list
python3 manage_cache.py delete <old_entries>

# Or clear all if needed
python3 manage_cache.py clear
```

**Typical sizes:**
- Small file (50 KB): ~1-2 MB cache
- Medium file (200 KB): ~3-5 MB cache  
- Large file (1 MB): ~10-20 MB cache

---

## Best Practices

### ✅ DO:

- **Keep cache enabled** by default (use_cache=true)
- **Delete cache** only when classification was wrong
- **Use manage_cache.py** for safe deletions
- **Monitor cache size** periodically
- **Include cache in backups** if you want to preserve across deployments

### ❌ DON'T:

- **Don't delete cache** after transformer failures (classification is still good!)
- **Don't delete cache** after validator failures
- **Don't manually edit** pkl files (they're binary)
- **Don't share cache** between different AI models/prompts

---

## Monitoring

### View Cache Activity in Logs

```bash
# Real-time monitoring
tail -f backend/logs/app.log | grep -i cache

# Example output:
✓ Cache hit for 3a2f5b8c1d4e...
  Saved cost: $2.1901
📂 Loaded cached classification for AISC90220W2019P1.xml
```

### Cache Hit vs Miss

**Cache Hit:**
```
✓ Cache hit for 3a2f5b8c1d4e...
[job_id] Using cached classification (saved $2.1901)
[job_id] Classify stage complete (from cache)
```

**Cache Miss:**
```
✗ Cache miss for 3a2f5b8c1d4e...
[job_id] Force fresh classification (cache disabled)
[job_id] Collected 1495 nodes for classification
💾 Cached classification for AISC90220W2019P1.xml
```

---

## Summary

**Key Points:**
- ✅ Cache saves $0.01-$0.20 per file on re-uploads
- ✅ Identified by SHA256 hash of content (not filename)
- ✅ Three management methods: CLI, API, filesystem
- ✅ Safe by default with confirmations
- ✅ Automatic caching and loading
- ✅ Delete only when classification is wrong

**Quick Commands:**
```bash
# List cache
python3 manage_cache.py list

# Delete cache
python3 manage_cache.py delete <key>

# View stats
python3 manage_cache.py stats

# API docs
http://localhost:8000/docs#/Cache%20Management
```

---

**Last Updated:** 14 May 2026  
**Version:** 1.0  
**Related Files:**
- `backend/app/utils/classification_cache.py` - Core module
- `backend/app/api/endpoints/cache.py` - API endpoints
- `manage_cache.py` - CLI tool
- `test_classification_cache.py` - Demo script
- `backend/cache/classifications/README.md` - Cache directory docs
