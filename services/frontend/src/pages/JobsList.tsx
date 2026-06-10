import { useMemo, useState, useRef, useEffect } from 'react';
import { I } from '../components/icons';
import { StatusBadge, FileIcon, CopyBtn, ProgressCell } from '../components/JobTableParts';
import type { UIJob } from '../types/api';
import { useAuth } from '../contexts/AuthContext';
import { formatBytes, formatCost, formatRelative } from '../utils/format';

interface JobsListProps {
  jobs: UIJob[];
  onOpen: (id: string) => void;
  onStop: (id: string) => void;
  onDelete: (id: string) => void;
  onRetry: (id: string) => void;
  onDownload: (job: UIJob) => void;
  onNewConversion: () => void;
  onBack: () => void;
}

export function JobsList({
  jobs, onOpen, onStop, onDelete, onRetry, onDownload, onNewConversion, onBack,
}: JobsListProps) {
  const { isAdmin } = useAuth();
  const [statusFilter, setStatusFilter] = useState('all');
  const [userFilter, setUserFilter]     = useState('all');
  const [search, setSearch]             = useState('');

  // Derive unique users from job list (admin only)
  const userOptions = useMemo(() => {
    if (!isAdmin) return [];
    const map = new Map<string, number>();
    jobs.forEach(j => { if (j.owner) map.set(j.owner.username, j.owner.id); });
    return Array.from(map.entries())
      .map(([username, id]) => ({ username, id }))
      .sort((a, b) => a.username.localeCompare(b.username));
  }, [jobs, isAdmin]);

  const counts = useMemo(() => {
    const base = userFilter === 'all' ? jobs : jobs.filter(j => j.owner?.username === userFilter);
    const c: Record<string, number> = { all: base.length };
    base.forEach(j => { c[j.status] = (c[j.status] ?? 0) + 1; });
    return c;
  }, [jobs, userFilter]);

  const filtered = useMemo(() => {
    let arr = jobs;
    if (isAdmin && userFilter !== 'all') arr = arr.filter(j => j.owner?.username === userFilter);
    if (statusFilter !== 'all') arr = arr.filter(j => j.status === statusFilter);
    if (search.trim()) {
      const q = search.toLowerCase();
      arr = arr.filter(j =>
        j.fileName.toLowerCase().includes(q) ||
        j.id.toLowerCase().includes(q) ||
        j.owner?.username.toLowerCase().includes(q)
      );
    }
    return arr;
  }, [jobs, statusFilter, userFilter, search, isAdmin]);

  return (
    <div>
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.List /></div>
          <div>
            <h1>Conversion Jobs</h1>
            <div className="sub">Real-time view of every ICC v2 conversion · auto-refreshing</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onBack}>Back to home</button>
          <button className="btn btn-primary" onClick={onNewConversion}>
            <I.Plus /> New conversion
          </button>
        </div>
      </div>

      {/* Filter bar */}
      <div className="jobs-bar">
        <div className="jobs-filters">
          {/* Status chips */}
          <div className="filter-chips">
            {[
              { k: 'all',     label: 'All' },
              { k: 'running', label: 'Running' },
              { k: 'queued',  label: 'Queued' },
              { k: 'paused',  label: 'Paused' },
              { k: 'failed',  label: 'Failed' },
              { k: 'done',    label: 'Completed' },
            ].map(opt => (
              <button
                key={opt.k}
                className={`chip ${statusFilter === opt.k ? 'active' : ''}`}
                onClick={() => setStatusFilter(opt.k)}
              >
                {opt.label}
                <span className="count">{counts[opt.k] ?? 0}</span>
              </button>
            ))}
          </div>

          {/* User filter dropdown — admin only */}
          {isAdmin && userOptions.length > 0 && (
            <>
              <div className="filter-divider" />
              <UserFilterDropdown
                options={userOptions}
                value={userFilter}
                onChange={setUserFilter}
                jobs={jobs}
              />
            </>
          )}
        </div>

        <div className="search-box">
          <I.Search />
          <input
            type="text"
            placeholder="Search file, job ID or user"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {search && <button className="copy-btn" onClick={() => setSearch('')}><I.X /></button>}
        </div>
      </div>

      <JobsTable
        jobs={filtered}
        isAdmin={isAdmin}
        onOpen={onOpen}
        onStop={onStop}
        onDelete={onDelete}
        onRetry={onRetry}
        onDownload={onDownload}
      />

      <div style={{ marginTop: 12, color: 'var(--muted)', fontSize: 12 }}>
        Showing <strong>{filtered.length}</strong> of {jobs.length} job{jobs.length === 1 ? '' : 's'} ·
        click any row to see full pipeline detail · <span className="kbd">Esc</span> to close
      </div>
    </div>
  );
}

interface JobsTableProps {
  jobs: UIJob[];
  isAdmin: boolean;
  onOpen: (id: string) => void;
  onStop: (id: string) => void;
  onDelete: (id: string) => void;
  onRetry: (id: string) => void;
  onDownload: (job: UIJob) => void;
}

// Cost/token columns are visible only to admin and super_admin

function JobsTable({ jobs, isAdmin, onOpen, onStop, onDelete, onRetry, onDownload }: JobsTableProps) {
  if (jobs.length === 0) {
    return (
      <div className="table-card">
        <div className="empty-state">
          <div className="es-icon"><I.Inbox /></div>
          <h3>No jobs match this filter</h3>
          <p>Try a different status, user or search term.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="table-card">
      <div className="table-wrap">
        <table className="jobs">
          <thead>
            <tr>
              <th>Input</th>
              <th>Job ID</th>
              {isAdmin && <th>User</th>}
              <th>Status</th>
              <th>Progress</th>
              {isAdmin && <th>Tokens (in / out)</th>}
              {isAdmin && <th>Cost</th>}
              <th style={{ textAlign: 'right', width: 146 }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map(job => {
              const inTok     = job.inputTokens  ?? 0;
              const outTok    = job.outputTokens ?? 0;
              const hasTokens = inTok > 0 || outTok > 0;
              return (
                <tr key={job.id} onClick={() => onOpen(job.id)}>
                  <td>
                    <div className="file-cell">
                      <FileIcon type={job.sourceType} />
                      <div className="meta">
                        <div className="name" title={job.fileName}>{job.fileName}</div>
                        <div className="size">{formatBytes(job.fileSize)} · {formatRelative(job.createdAt)}</div>
                      </div>
                    </div>
                  </td>
                  <td className="jobid">
                    {job.id}
                    <CopyBtn value={job.id} />
                  </td>
                  {isAdmin && (
                    <td onClick={e => e.stopPropagation()}>
                      {job.owner ? (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <span className="avatar" style={{ width: 24, height: 24, fontSize: 10, flexShrink: 0 }}>
                            {job.owner.username[0].toUpperCase()}
                          </span>
                          <span style={{ fontSize: 12, fontWeight: 600 }}>{job.owner.username}</span>
                        </div>
                      ) : (
                        <span style={{ color: 'var(--muted-2)', fontSize: 12 }}>—</span>
                      )}
                    </td>
                  )}
                  <td><StatusBadge status={job.status} /></td>
                  <td><ProgressCell job={job} showStageRail={true} /></td>
                  {isAdmin && (
                    <td className="token-cell">
                      {hasTokens ? (
                        <>
                          <div>
                            <span className="in">{inTok.toLocaleString('en-US')}</span>
                            <span className="sep">·</span>
                            <span className="out">{outTok.toLocaleString('en-US')}</span>
                          </div>
                          <div className="total">{(inTok + outTok).toLocaleString('en-US')} total</div>
                        </>
                      ) : (
                        <span style={{ color: 'var(--muted-2)' }}>—</span>
                      )}
                    </td>
                  )}
                  {isAdmin && <td className="cost-cell">{formatCost(job.cost_usd)}</td>}
                  <td onClick={(e) => e.stopPropagation()}>
                    <div className="actions-cell">
                      {(job.status === 'running' || job.status === 'queued') && (
                        <button className="icon-btn danger" title="Stop job" onClick={() => onStop(job.id)}><I.Stop /></button>
                      )}
                      {job.status === 'paused' && (
                        <button className="icon-btn primary" title="Resume job" onClick={() => onRetry(job.id)}><I.Play /></button>
                      )}
                      {job.status === 'failed' && (
                        <button className="icon-btn primary" title="Retry" onClick={() => onRetry(job.id)}><I.Retry /></button>
                      )}
                      {job.status === 'done' && (
                        <button className="icon-btn primary" title="Download ICC v2 XML" onClick={() => onDownload(job)}><I.Download /></button>
                      )}
                      <DeleteBtn jobId={job.id} onDelete={onDelete} />
                      <button className="icon-btn" title="View details" onClick={() => onOpen(job.id)}><I.Eye /></button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// ── User filter dropdown ─────────────────────────────────────────────────────
interface UserOption { id: number; username: string }

function UserFilterDropdown({
  options, value, onChange, jobs,
}: {
  options: UserOption[];
  value: string;
  onChange: (v: string) => void;
  jobs: UIJob[];
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener('mousedown', handleClick);
    return () => document.removeEventListener('mousedown', handleClick);
  }, []);

  const jobCountFor = (username: string) =>
    username === 'all' ? jobs.length : jobs.filter(j => j.owner?.username === username).length;

  const label = value === 'all' ? 'All users' : value;
  const initial = value === 'all' ? null : value[0].toUpperCase();

  return (
    <div className="ufd-wrap" ref={ref}>
      <button className={`ufd-trigger ${open ? 'open' : ''}`} onClick={() => setOpen(o => !o)}>
        {initial ? (
          <span className="avatar" style={{ width: 18, height: 18, fontSize: 9, flexShrink: 0 }}>
            {initial}
          </span>
        ) : (
          <I.User />
        )}
        <span className="ufd-label">{label}</span>
        <I.Chevron className="ufd-chevron" />
      </button>

      {open && (
        <div className="ufd-menu">
          <div className="ufd-menu-header">Filter by user</div>
          {[{ id: -1, username: 'all' }, ...options].map(u => {
            const active = value === u.username;
            const count  = jobCountFor(u.username);
            return (
              <button
                key={u.id}
                className={`ufd-option ${active ? 'active' : ''}`}
                onClick={() => { onChange(u.username); setOpen(false); }}
              >
                {u.username === 'all' ? (
                  <span className="ufd-opt-avatar ufd-opt-avatar-all"><I.User /></span>
                ) : (
                  <span className="ufd-opt-avatar">
                    {u.username[0].toUpperCase()}
                  </span>
                )}
                <span className="ufd-opt-name">
                  {u.username === 'all' ? 'All users' : u.username}
                </span>
                <span className="ufd-opt-count">{count}</span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

function DeleteBtn({ jobId, onDelete }: { jobId: string; onDelete: (id: string) => void }) {
  const [confirming, setConfirming] = useState(false);
  return (
    <div className="delete-btn-wrap">
      <button
        className={`icon-btn${confirming ? ' danger active' : ''}`}
        title={confirming ? 'Click to confirm delete' : 'Delete job'}
        onClick={(e) => { e.stopPropagation(); confirming ? onDelete(jobId) : setConfirming(true); }}
      >
        <I.Trash />
      </button>
      {confirming && (
        <button
          className="icon-btn"
          title="Cancel"
          onClick={(e) => { e.stopPropagation(); setConfirming(false); }}
        >
          <I.X />
        </button>
      )}
    </div>
  );
}
