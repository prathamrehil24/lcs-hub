import { useState } from 'react';
import { I } from './icons';
import { STAGE_DEFS } from '../types/api';
import type { UIJob } from '../types/api';
import { statusLabel, totalProgress } from '../utils/format';

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`status-badge ${status}`}>
      <span className="sb-dot" />
      {statusLabel(status)}
    </span>
  );
}

export function FileIcon({ type }: { type: string }) {
  const ext = type === 'json' ? 'JSON' : type === 'url' ? 'URL' : 'XML';
  return (
    <div className="file-icon">
      <span className="ext">{ext}</span>
    </div>
  );
}

export function CopyBtn({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      className="copy-btn"
      onClick={(e) => {
        e.stopPropagation();
        navigator.clipboard?.writeText(value);
        setCopied(true);
        setTimeout(() => setCopied(false), 1200);
      }}
      title="Copy"
    >
      {copied ? <I.Check /> : <I.Copy />}
    </button>
  );
}

export function ProgressCell({ job, showStageRail }: { job: UIJob; showStageRail: boolean }) {
  const pct = totalProgress(job);
  const currentStage = STAGE_DEFS[job.currentStageIndex];
  const fillClass =
    job.status === 'failed' ? 'failed' :
    job.status === 'paused' ? 'paused' :
    job.status === 'done'   ? 'done' :
    job.status === 'running' ? 'running' : '';

  return (
    <div className="progress-cell">
      <div className="top-row">
        <span className="stage-label">
          {job.status === 'done' ? 'Completed' :
           job.status === 'queued' ? 'Waiting in queue' :
           `${job.currentStageIndex + 1}/${STAGE_DEFS.length} · ${currentStage?.name ?? ''}`}
        </span>
        <span className="pct">{Math.round(pct * 100)}%</span>
      </div>
      <div className="progress-track">
        <div className={`progress-fill ${fillClass}`} style={{ width: (pct * 100) + '%' }} />
      </div>
      {showStageRail && (
        <div className="stage-pips">
          {STAGE_DEFS.map((s, i) => {
            // Prefer real DB stage status when available
            const dbStage = job.stages?.[i];
            let cls = '';
            if (dbStage) {
              if (dbStage.status === 'completed') cls = 'done';
              else if (dbStage.status === 'running') cls = 'running';
              else if (dbStage.status === 'failed') cls = 'failed';
              // pending/skipped — fall through to index-based inference
            }
            if (!cls) {
              if (job.status === 'done') cls = i <= job.currentStageIndex ? 'done' : '';
              else if (i < job.currentStageIndex) cls = 'done';
              else if (i === job.currentStageIndex) {
                if (job.status === 'failed') cls = 'failed';
                else if (job.status === 'running') cls = 'running';
              }
            }
            return <div key={s.key} className={`pip ${cls}`} title={s.name} />;
          })}
        </div>
      )}
    </div>
  );
}
