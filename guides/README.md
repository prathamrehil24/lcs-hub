# User Guides & Learning Materials

This folder contains **human-readable documentation** - guides, tutorials, and reference materials to help you understand and use the system.

## 📚 Learning & Understanding

### AI & Machine Learning
- **[AI_LEARNING_AND_ACCURACY.md](AI_LEARNING_AND_ACCURACY.md)** ⭐ MUST READ for AI beginners
  - Why LLMs aren't 100% accurate
  - How to improve classification accuracy (85% → 95%)
  - Few-shot learning, RAG, human validation
  - Practical roadmap for your project
  - **Read this first if this is your first AI project!**

### Cost Management
- **[COST_TRACKING_GUIDE.md](COST_TRACKING_GUIDE.md)** - How to track and optimize AI costs
  - View cost reports
  - Understand pricing
  - Optimize spending

### Cache Management
- **[CACHE_MANAGEMENT.md](CACHE_MANAGEMENT.md)** - Complete cache system guide
  - How caching works (saves money!)
  - Cache structure and identification
  - Three management methods (CLI, API, filesystem)
  - Use cases and troubleshooting
  
- **[CACHE_QUICK_REFERENCE.md](CACHE_QUICK_REFERENCE.md)** - Quick reference card
  - Common commands (copy-paste ready)
  - Quick scenarios
  - When to delete cache

## 📖 Historical Documentation

### Session Summaries
Detailed session reports showing how the system was built:

- **[SESSION_2_SUMMARY.md](SESSION_2_SUMMARY.md)** - Core pipeline implementation
- **[SESSION_3_SUMMARY.md](SESSION_3_SUMMARY.md)** - Frontend development
- **[SESSION_4_SUMMARY.md](SESSION_4_SUMMARY.md)** - UI completion & debugging
- **[SESSION_5_SUMMARY.md](SESSION_5_SUMMARY.md)** - Real-time progress & logging

### Development Guide
- **[DEVELOPMENT.md](DEVELOPMENT.md)** - Development workflow and best practices

---

## 🎯 Quick Start Guide

**New to the project?** Read in this order:

1. **Start here**: [../README.md](../README.md) - Project overview and setup
2. **Understand AI**: [AI_LEARNING_AND_ACCURACY.md](AI_LEARNING_AND_ACCURACY.md) - How AI works in this project
3. **Save money**: [CACHE_QUICK_REFERENCE.md](CACHE_QUICK_REFERENCE.md) - Cache management basics
4. **Track costs**: [COST_TRACKING_GUIDE.md](COST_TRACKING_GUIDE.md) - Monitor spending
5. **Deep dive**: [CACHE_MANAGEMENT.md](CACHE_MANAGEMENT.md) - Advanced cache features

**Need technical details?** See [../docs/](../docs/) folder for implementation documentation.

**Need agent/system docs?** See root folder files (DOCUMENTATION_MAP.md, PROGRESS.md, etc.)

---

## 📂 Folder Structure Context

```
XML1-2/
├── guides/                          ← YOU ARE HERE (Human-readable guides)
│   ├── AI_LEARNING_AND_ACCURACY.md
│   ├── CACHE_MANAGEMENT.md
│   ├── CACHE_QUICK_REFERENCE.md
│   ├── COST_TRACKING_GUIDE.md
│   ├── SESSION_*_SUMMARY.md
│   └── DEVELOPMENT.md
│
├── docs/                            ← Technical implementation docs
│   ├── Project_Overview_Architecture.md
│   ├── ICC_XML_V1_to_V2_Conversion.md
│   └── ICC_XML2_*.md
│
├── README.md                        ← Main project overview
├── DOCUMENTATION_MAP.md             ← Navigation for all docs
├── PROGRESS.md                      ← Current session progress
├── COST_TRACKING_IMPLEMENTATION.md  ← Implementation details
│
├── backend/                         ← Python FastAPI server
├── frontend/                        ← React TypeScript UI
└── [tools & scripts]                ← manage_cache.py, demo_*.py, etc.
```

---

**Questions?** Start with the main [README.md](../README.md) or ask!
