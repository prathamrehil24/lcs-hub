export function formatBytes(b: number | null | undefined): string {
  if (b == null) return '—';
  if (b < 1024) return b + ' B';
  if (b < 1024 * 1024) return (b / 1024).toFixed(1) + ' KB';
  if (b < 1024 * 1024 * 1024) return (b / (1024 * 1024)).toFixed(2) + ' MB';
  return (b / (1024 * 1024 * 1024)).toFixed(2) + ' GB';
}

export function formatNum(n: number | null | undefined): string {
  if (n == null || n === 0) return '—';
  return n.toLocaleString('en-US');
}

export function formatCost(c: number | null | undefined): string {
  if (c == null || c === 0) return '—';
  if (c >= 0.01) return '$' + c.toFixed(4);
  return '$' + c.toFixed(5);
}

export function formatRelative(ts: number): string {
  const d = Date.now() - ts;
  if (d < 60_000) return Math.max(1, Math.floor(d / 1000)) + 's ago';
  if (d < 3_600_000) return Math.floor(d / 60_000) + 'm ago';
  if (d < 86_400_000) return Math.floor(d / 3_600_000) + 'h ago';
  return Math.floor(d / 86_400_000) + 'd ago';
}

export function formatExactTime(ts: number): string {
  const d = new Date(ts);
  const today = new Date();
  const same = d.toDateString() === today.toDateString();
  const time = d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false });
  if (same) return time;
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) + ' · ' + time;
}

export function statusLabel(s: string): string {
  return ({ running: 'Running', done: 'Completed', failed: 'Failed', paused: 'Paused', queued: 'Queued' } as Record<string, string>)[s] || s;
}

import type { UIJob } from '../types/api';
import { STAGE_DEFS } from '../types/api';

export function totalProgress(job: UIJob): number {
  if (job.status === 'done') return 1;
  if (job.status === 'queued') return 0;
  // Use weighted stage calc when the backend is tracking stages in DB
  const hasTrackedStages = job.stages?.some(s => s.status === 'running' || s.status === 'completed');
  if (hasTrackedStages) {
    const totalWeight = STAGE_DEFS.reduce((s, st) => s + st.weight, 0);
    const completedWeight = STAGE_DEFS.slice(0, job.currentStageIndex).reduce((s, st) => s + st.weight, 0);
    const inStage = (STAGE_DEFS[job.currentStageIndex]?.weight ?? 0) * (job.stageProgress ?? 0);
    return Math.min(1, (completedWeight + inStage) / totalWeight);
  }
  // Fall back to raw backend progress percentage
  return Math.min(1, (job.progress ?? 0) / 100);
}
