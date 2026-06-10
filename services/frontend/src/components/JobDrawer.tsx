import { useEffect, useRef, useState } from 'react';
import { I } from './icons';
import { StatusBadge, FileIcon } from './JobTableParts';
import type { UIJob, ActivityEvent } from '../types/api';
import { STAGE_DEFS } from '../types/api';
import { formatBytes, formatNum, formatCost, formatRelative } from '../utils/format';
import { conversionAPI } from '../services/api';

interface JobDrawerProps {
  job: UIJob;
  isAdmin: boolean;
  onClose: () => void;
  onStop: (id: string) => void;
  onDelete: (id: string) => void;
  onRetry: (id: string) => void;
  onDownload: (job: UIJob) => void;
}

const TERMINAL_STATUSES = new Set(['done', 'failed', 'paused']);

function eventClass(type: string): string {
  if (type.includes('COMPLETED') || type.includes('CREATED') || type === 'job_completed') return 'ok';
  if (type.includes('FAILED') || type === 'job_failed') return 'err';
  if (type.includes('STARTED') || type === 'job_started') return 'info';
  if (type.includes('INTERRUPTED') || type.includes('PAUSED')) return 'warn';
  return 'info';
}

export function JobDrawer({ job, isAdmin, onClose, onStop, onDelete, onRetry, onDownload }: JobDrawerProps) {
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const fetchEvents = async () => {
      try {
        const data = await conversionAPI.getActivityEvents(100, job.id);
        // API returns newest-first; reverse for chronological display
        setEvents([...data].reverse());
      } catch { /* ignore */ }
    };

    fetchEvents();

    if (!TERMINAL_STATUSES.has(job.status)) {
      const interval = setInterval(fetchEvents, 2000);
      return () => clearInterval(interval);
    }
  }, [job.id, job.status]);

  // Auto-scroll to bottom when new events arrive
  useEffect(() => {
    if (logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [events]);

  return (
    <>
      <div className="drawer-mask" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <FileIcon type={job.sourceType} />
          <div className="meta-block">
            <h2>{job.fileName}</h2>
            <div className="sub">
              <span className="mono">{job.id}</span> · {formatBytes(job.fileSize)} · {formatRelative(job.createdAt)}
            </div>
            <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
              <StatusBadge status={job.status} />
              {job.status === 'paused' && (
                <button className="btn btn-secondary btn-sm" onClick={() => onRetry(job.id)}>
                  <I.Play /> Resume
                </button>
              )}
              {job.status === 'failed' && (
                <button className="btn btn-secondary btn-sm" onClick={() => onRetry(job.id)}>
                  <I.Retry /> Retry
                </button>
              )}
              {(job.status === 'running' || job.status === 'queued') && (
                <button className="btn btn-secondary btn-sm" onClick={() => onStop(job.id)}>
                  <I.Stop /> Stop
                </button>
              )}
              {job.status === 'done' && (
                <button className="btn btn-primary btn-sm" onClick={() => onDownload(job)}>
                  <I.Download /> Download ICC v2
                </button>
              )}
              <DrawerDeleteBtn jobId={job.id} onDelete={onDelete} onClose={onClose} />
            </div>
          </div>
          <button className="close" onClick={onClose}><I.X /></button>
        </div>

        <div className="drawer-body">
          <section>
            <h4>Summary</h4>
            <div className="stat-grid">
              {isAdmin && <div className="stat"><div className="lbl">Input tokens</div><div className="val">{formatNum(job.inputTokens)}</div></div>}
              {isAdmin && <div className="stat"><div className="lbl">Output tokens</div><div className="val">{formatNum(job.outputTokens)}</div></div>}
              {isAdmin && <div className="stat"><div className="lbl">Total cost</div><div className="val">{formatCost(job.cost_usd)}</div></div>}
              <div className="stat"><div className="lbl">Model</div><div className="val" style={{ fontSize: 14 }}>{job.model.name}</div></div>
            </div>
          </section>

          <section>
            <h4>Pipeline stages</h4>
            <div className="stage-list">
              {STAGE_DEFS.map((s, i) => {
                const backendStage = job.stages?.[i];
                const bStatus = backendStage?.status ?? 'pending';
                let cls = '';
                let timeLabel = '—';

                if (bStatus === 'completed') {
                  cls = 'done';
                  timeLabel = backendStage?.duration_ms != null
                    ? (backendStage.duration_ms / 1000).toFixed(2) + 's'
                    : '—';
                } else if (bStatus === 'running') {
                  cls = 'running';
                  timeLabel = Math.round(job.stageProgress * 100) + '%';
                } else if (bStatus === 'failed') {
                  cls = 'failed';
                  timeLabel = 'errored';
                } else {
                  // pending/skipped — infer from index
                  if (i < job.currentStageIndex) { cls = 'done'; timeLabel = '—'; }
                  else if (i === job.currentStageIndex && job.status === 'done') { cls = 'done'; }
                }

                return (
                  <div key={s.key} className={`stage-row ${cls}`}>
                    <div className="stage-mark">{cls === 'done' ? <I.Check /> : (i + 1)}</div>
                    <div>
                      <div className="stage-name">{s.name}</div>
                      <div className="stage-desc">{s.desc}</div>
                    </div>
                    <div className="stage-time">{timeLabel}</div>
                  </div>
                );
              })}
            </div>
          </section>

          {job.status === 'failed' && job.error && (
            <section>
              <h4>Error</h4>
              <div style={{
                background: 'var(--red-50)', border: '1px solid color-mix(in oklab, var(--red) 20%, var(--border))',
                borderRadius: 10, padding: '12px 14px', color: 'var(--red)', fontSize: 12.5,
                fontFamily: "'JetBrains Mono', monospace",
              }}>{job.error}</div>
            </section>
          )}

          <section>
            <h4>Activity log</h4>
            <div className="log-stream" ref={logRef}>
              {events.length === 0 ? (
                <div style={{ color: 'var(--text-muted)', fontStyle: 'italic' }}>No events yet…</div>
              ) : events.map(e => (
                <div key={e.id}>
                  <span className="ts">[{new Date(e.created_at).toISOString().slice(11, 19)}]</span>{' '}
                  <span className={eventClass(e.event_type)}>{e.event_type.toUpperCase()}</span>{' '}
                  {e.message}
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </>
  );
}

function DrawerDeleteBtn({ jobId, onDelete, onClose }: { jobId: string; onDelete: (id: string) => void; onClose: () => void }) {
  const [confirming, setConfirming] = useState(false);
  if (confirming) {
    return (
      <>
        <button className="btn btn-secondary btn-sm" style={{ color: 'var(--red)' }}
          onClick={() => { onDelete(jobId); onClose(); }}>
          Confirm delete
        </button>
        <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(false)}>Cancel</button>
      </>
    );
  }
  return (
    <button className="btn btn-ghost btn-sm" onClick={() => setConfirming(true)}>
      <I.Trash /> Delete
    </button>
  );
}

