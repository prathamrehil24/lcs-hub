# Cache Management - Quick Reference Card

## 🎯 Purpose
Save money by not re-running AI classification ($0.01-$0.20 per file).

## 🔑 Key Concept
- Cache identified by **SHA256 hash of file content** (not filename)
- Same content = cache hit (FREE!)
- Different content = cache miss (AI runs)

## 📋 Common Commands

### List Cache
```bash
python3 manage_cache.py list
python3 manage_cache.py list --verbose
```

### View Stats
```bash
python3 manage_cache.py stats
python3 test_classification_cache.py
```

### Delete Specific Cache
```bash
# 1. List to get key
python3 manage_cache.py list

# 2. Delete (use first 12+ chars of key)
python3 manage_cache.py delete 3a2f5b8c1d4e
```

### Clear All Cache
```bash
python3 manage_cache.py clear
# Requires typing 'DELETE ALL' to confirm
```

## 🌐 API Endpoints

```bash
# List
curl http://localhost:8000/api/cache/list

# Stats
curl http://localhost:8000/api/cache/stats

# Delete
curl -X DELETE http://localhost:8000/api/cache/delete/3a2f5b8c

# Clear all
curl -X DELETE http://localhost:8000/api/cache/clear
```

**Docs**: http://localhost:8000/docs#/Cache%20Management

## 🎬 Common Scenarios

### Scenario 1: Classification Was Wrong
```bash
python3 manage_cache.py delete <key>
# Re-upload file → fresh classification
```

### Scenario 2: Updated AI Prompt
```bash
python3 manage_cache.py clear
# All files will re-classify with new prompt
```

### Scenario 3: Transformer Bug Fixed
```bash
# DON'T delete cache!
# Just re-upload → cache reused (FREE!)
```

### Scenario 4: Testing
```bash
# Keep cache enabled (default)
# Classification cached, transformer runs fresh
```

### Scenario 5: Force Fresh
```bash
# Upload with cache disabled
curl -X POST http://localhost:8000/api/convert \
  -F "file=@doc.xml" \
  -F "use_cache=false"
```

## ✅ When to Delete Cache

**DELETE when:**
- ❌ Classification incorrect
- 🔄 Updated AI prompts
- 🧪 Testing classification improvements

**DON'T DELETE when:**
- ✅ Transformer failed (classification still good!)
- ✅ Validator failed (classification still good!)
- ✅ Testing output format
- ✅ Just experimenting with parameters

## 💰 Cost Savings Example

```
Without cache:
  Upload 1: $0.15
  Fix bug
  Upload 2: $0.15
  Total: $0.30

With cache:
  Upload 1: $0.15 (cached)
  Fix bug
  Upload 2: $0.00 (from cache!)
  Total: $0.15 ✅ SAVED $0.15
```

## 📁 Cache Location
```
backend/cache/classifications/
└── {SHA256_hash}/
    ├── classified_tree.pkl
    ├── metadata.json
    └── source_metadata.json
```

## 🔍 Monitor Cache

```bash
# Watch logs for cache activity
tail -f backend/logs/app.log | grep -i cache

# Output examples:
✓ Cache hit for 3a2f5b8c... (saved $2.19)
✗ Cache miss for 7d4e1f9a... (will classify)
💾 Cached classification for doc.xml
```

## ⚠️ Important Notes

- Cache key = content hash (filename doesn't matter)
- Renaming file doesn't change cache key
- Editing file content creates new cache key
- Cache persists across server restarts
- No false positives (SHA256 collision-proof)

## 📚 Full Documentation
See `CACHE_MANAGEMENT.md` for complete guide.

---

**Quick Start:**
1. Upload file → AI runs → Cached
2. Re-upload same file → Cache used → FREE!
3. If classification wrong → Delete cache → Re-upload

**Default behavior**: Cache enabled (smart and cost-effective!)
