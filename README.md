# LCS Hub - Multi-Service Platform (v1)

> **A consolidated, multi-service platform hosting tools for XML conversion, AI-powered alt-text generation, and document package transformations.**

This repository organizes what were previously independent codebases and services into a clean, unified, and professional monorepo-style structure. It allows running all services together with a single command and sharing configurations smoothly.

---

## 🏗️ Reorganized Monorepo Structure

The platform is organized into self-contained services under the `services/` directory, sharing global environment configurations and gateway reverse-proxy rules at the root level.

```
LCS-hub-v1/
├── services/                  ← Microservices & Applications
│   ├── icc-xml-api/           ← FastAPI backend for ICC XML Converter (formerly backend/)
│   ├── frontend/              ← React/Vite TypeScript dashboard UI (formerly frontend/)
│   ├── pdf-alt-text/          ← PDF Alt Text Generation Service (formerly pdf-alt-text-api/)
│   ├── epub-alt-text/         ← EPUB Alt Text Generation Service (formerly epub-alt-text-api/)
│   └── pdf-to-epub/           ← PDF to EPUB Conversion Service (formerly pdf-to-epub_v2/)
│
├── nginx/                     ← Gateway reverse proxy config
│   └── nginx.conf             ← Nginx routing to match upstreams
│
├── docs/                      ← Technical specifications & architecture logs
├── guides/                    ← User-facing onboarding, quickstarts, and references
├── examples/                  ← Sample XML files and conversion scripts
├── scripts/                   ← Maintenance, CLI tools, and development scripts
├── patches/                   ← Fix guides per publication
├── Review/                    ← Reviewed publications (XML V1 & V2 pairs)
│
├── .env                       ← Unified environment configuration (Shared)
├── .env.example               ← Consolidated environment configuration template
├── docker-compose.yml         ← Orchestrator for all services
├── .gitignore                 ← Git ignore rules
└── README.md                  ← This file (unified instructions)
```

---

## ⚡ Quick Start (Run Everything)

The easiest way to run the entire suite of services is using **Docker Compose**.

### Prerequisites
- **Docker** and **Docker Compose** installed.
- Valid API keys (e.g., OpenAI/Impelsys Heimdall proxy, AWS credentials).

### 1. Configure the Environment
Copy the consolidated environment file at the root:
```bash
cp .env.example .env
```
Edit `.env` to supply active API keys and endpoints:
```env
OPENAI_API_KEY=your_api_key_here
OPENAI_BASE_URL=https://heimdall.impelsys-innovationlab.com/
AWS_ACCESS_KEY_ID=your_aws_key
AWS_SECRET_ACCESS_KEY=your_aws_secret
```

### 2. Launch the Platform
Start the entire stack in the background:
```bash
docker compose up --build -d
```

Once up, the Nginx gateway is exposed on **localhost:80** and proxies requests dynamically:
- **Frontend Dashboard**: `http://localhost/`
- **FastAPI Core Backend**: `http://localhost/api/` (Swagger: `http://localhost/api/docs`)
- **PDF Alt-Text Service**: `http://localhost/alttext/`
- **EPUB Alt-Text Service**: `http://localhost/alttext-epub/`
- **PDF to EPUB Converter**: `http://localhost/pdf2epub/`

### 3. Tear Down
To stop and remove all containers:
```bash
docker compose down
```

---

## 🛠️ CLI & Maintenance Scripts

All CLI scripts are centralized inside the `scripts/` directory.

### Classification Cache Manager
Run the cache management script to view savings or clear cached results:
```bash
python3 scripts/manage_cache.py list
python3 scripts/manage_cache.py stats
```

### Run Conversion Tests
Test the XML transformer locally outside of Docker:
```bash
# Verify transformer completeness
python3 scripts/test_transformer_complete.py

# Convert single publication
python3 scripts/run_single_convert.py

# Reconvert all XML v1 files under Review/
python3 scripts/run_reconvert.py
```

---

## 🔒 Shared Security and Environment
Previously, each project maintained its own environment files and duplicate keys. We have unified this:
1. **Unified Environment Configuration**: A single `.env` at the root controls the variables for all services.
2. **Context Separation**: Individual service folders do not contain `.env` files. The root `docker-compose.yml` maps and passes necessary settings to each service container dynamically during boot.
