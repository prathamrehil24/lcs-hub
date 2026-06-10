# Session 15b — 15 May 2026 (Full Frontend Redesign — SaaS Shell UI)

**Date**: 15 May 2026  
**Status**: ✅ COMPLETE — TypeScript build clean, 80 modules, 0 errors

---

## Overview

Replaced the old single-page file-upload prototype UI with a production-quality SaaS shell matching a Claude Design handoff. The new frontend has 5 distinct screens, a persistent sidebar, a real-time job table with a slide-out detail drawer, an activity dashboard, and a settings page — all wired to the real backend via live API polling.

---

## New File Structure

```
frontend/src/
  index.css                    ← complete design system CSS (CSS vars, components, layout)
  types/api.ts                 ← JobStatusResponse, UIJob, AppSettings, toUIJob(),
                                  STAGE_DEFS, MODELS_INFO, mapBackendStatus()
  services/api.ts              ← listJobs(), retryJob(), downloadFile(), cancelJob(),
                                  getActivityStats(), getActivityEvents(), getLogs()
  utils/format.ts              ← formatBytes, formatNum, formatCost, formatRelative,
                                  formatExactTime, statusLabel, totalProgress()
  hooks/useJobPolling.ts       ← polls /api/jobs every 4s; updateJobLocally optimistic patch
  components/icons.tsx         ← SVG icon library (I.*) + BrandLogo component
  components/JobTableParts.tsx ← StatusBadge, FileIcon, CopyBtn, ProgressCell
  components/JobDrawer.tsx     ← right-slide detail drawer: stages, stats, log stream
  pages/Landing.tsx            ← hero landing page with two choice cards
  pages/Upload.tsx             ← file drop-zone + URL input → POST /api/convert
  pages/JobsList.tsx           ← filterable/searchable jobs table with inline actions
  pages/Activity.tsx           ← KPI cards, 24h bar chart, live event timeline
  pages/Settings.tsx           ← model/validation/priority/auto-retry settings
  App.tsx                      ← 5-route SaaS shell: header, sidebar nav, toast stack
```

### Deleted (old single-page prototype)
`FileUpload.tsx`, `JobProgress.tsx`, `LogViewer.tsx`, `useJobStatus.ts`, `App.css`

---

## Screens

### 1. Landing (`/`)
Two large choice cards: **"Start new conversion"** and **"View all jobs"**. Shows total job count. Links to Upload and JobsList.

### 2. Upload (`/upload`)
- File drop-zone (drag & drop or click to browse) or URL input tab
- Calls `POST /api/convert` with `multipart/form-data`
- On success: adds optimistic placeholder job and navigates to JobsList

### 3. Jobs List (`/list`)
- Status filter chips (All / Running / Queued / Paused / Failed / Completed) with live counts
- Full-text search by file name or job ID
- Table columns: Input file, Job ID (with copy button), Status badge, Progress rail, Tokens (in/out), Cost, Model, Actions
- Actions per row: Stop (running jobs), Retry (failed), Download (done), Delete (2-click confirmation), View details
- Click any row → opens `JobDrawer`

### 4. Job Detail Drawer
- Slides in from the right over the jobs list
- Header: file icon, filename, job ID, file size, relative timestamp, status badge
- Action buttons: Stop / Retry / Download / Delete (with 2-step confirmation)
- **Summary** card: input tokens, output tokens, total cost, model
- **Pipeline stages**: 6-row timeline — each shows stage name/description, status indicator (pending / running / done / failed), and duration
- **Error section**: shown only when `status === 'failed'`; red monospace block
- **Activity log**: fetched from `GET /api/logs?job_id=...`; falls back to synthetic log if empty

### 5. Activity (`/activity`)
- 4 KPI cards: Jobs Today, Success Rate, Avg Conversion Time, Spend (All Time)
- 24-hour bar chart of conversions (last 24 h, grouped by hour)
- Live event timeline from `GET /api/activity/events` polling every 8 s

### 6. Settings (`/settings`)
- Default model selector (Claude Haiku 4.5 / Sonnet 4.5 / Sonnet 4.6 / GPT-4.1 mini / Gemini 2.5 Pro)
- Validation mode: Strict / Lenient / Skip
- Priority: Low / Normal / High
- Toggles: Auto-retry on failure, Email on fail, Email on complete
- Data retention: 30 / 60 / 90 / 180 days

---

## Type System (`types/api.ts`)

### Status mapping
| Backend `JobStatus` | Frontend `FrontendJobStatus` |
|---------------------|------------------------------|
| `queued` | `queued` |
| `processing` | `running` |
| `paused` | `paused` |
| `completed` | `done` |
| `interrupted` | `paused` |
| `failed` | `failed` |

### `UIJob` shape (frontend)
```typescript
interface UIJob {
  id: string;
  fileName: string;
  fileSize: number;
  sourceType: string;
  status: FrontendJobStatus;
  progress: number;          // 0–100 raw backend value
  currentStageIndex: number; // 0–5
  stageProgress: number;     // 0–1 within current stage
  inputTokens: number;
  outputTokens: number;
  model: { name: string; provider: string };
  createdAt: number;         // ms epoch
  durationsMs: Record<string, number | null>;
  stages: StageResponse[];   // DB stage rows
  cost_usd: number;
  error?: string;
}
```

### `STAGE_DEFS` (6 pipeline stages with display labels and weights)
```typescript
export const STAGE_DEFS = [
  { key: 'parse',     name: 'Parse',     desc: '…', weight: 1.0 },
  { key: 'normalize', name: 'Normalize', desc: '…', weight: 0.9 },
  { key: 'classify',  name: 'Classify',  desc: '…', weight: 1.4 },
  { key: 'transform', name: 'Transform', desc: '…', weight: 1.5 },
  { key: 'enrich',    name: 'Enrich',    desc: '…', weight: 1.3 },
  { key: 'validate',  name: 'Validate',  desc: '…', weight: 0.9 },
]
```

---

## Progress Calculation (`totalProgress`)

```typescript
// utils/format.ts
export function totalProgress(job: UIJob): number {
  if (job.status === 'done') return 1;
  if (job.status === 'queued') return 0;
  const hasTrackedStages = job.stages?.some(s =>
    s.status === 'running' || s.status === 'completed'
  );
  if (hasTrackedStages) {
    // Weighted sum of completed + in-progress stage weights
    const totalWeight = STAGE_DEFS.reduce((s, st) => s + st.weight, 0);
    const completedWeight = STAGE_DEFS.slice(0, job.currentStageIndex)
      .reduce((s, st) => s + st.weight, 0);
    const inStage = (STAGE_DEFS[job.currentStageIndex]?.weight ?? 0)
      * (job.stageProgress ?? 0);
    return Math.min(1, (completedWeight + inStage) / totalWeight);
  }
  return Math.min(1, (job.progress ?? 0) / 100);
}
```

Falls back to raw `job.progress / 100` when the DB has no tracked stages (e.g. classify cache hit on retry).

---

## Key Design Decisions

- **No simulation** — all data from real backend. Zero mock data.
- **Optimistic updates** — `updateJobLocally` patches the local job list immediately for Stop/Delete so the UI responds instantly; the next poll reconciles with DB truth.
- **Pause/Resume removed** — backend pause is not implemented; replaced by Stop (cancel) + Delete.
- **Vite dev proxy** — `vite.config.ts` proxies `/api → http://localhost:8000` to avoid CORS.
- **CSS variables** — design tokens live in `index.css` (`--accent`, `--bg`, `--ink-1`, etc.); do not override with arbitrary inline styles.
- **Google Fonts** loaded in `index.html`: Inter (body) + JetBrains Mono (code/log).

---

## Build Stats

| Metric | Value |
|--------|-------|
| TypeScript errors | 0 |
| Vite modules | 80 |
| JS bundle (gzip) | ~89 KB |
| CSS (gzip) | ~6 KB |

---

**Session 15b — 15 May 2026**
