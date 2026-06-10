import { useMemo, useState, useEffect, useCallback } from 'react';
import { I } from '../components/icons';
import type { UIJob, ActivityStats, ActivityEvent, DeletedJobSummary, DeletedJobsPage, UserBreakdown, DailyTrend } from '../types/api';
import { conversionAPI } from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import { formatCost, formatNum, formatRelative, formatExactTime } from '../utils/format';

interface ActivityProps {
  jobs: UIJob[];
  onOpenJob: (id: string) => void;
  onGoList: () => void;
}

type Tab = 'overview' | 'users' | 'events' | 'deleted';
type EventKind = 'created' | 'stage' | 'done' | 'failed' | 'paused' | 'running' | 'other';

interface UIEvent {
  ts: number;
  kind: EventKind;
  jobId: string | null;
  fileName: string;
  title: string;
}

function eventIcon(kind: EventKind) {
  switch (kind) {
    case 'created': return { ic: <I.Plus />,      cls: 'blue' };
    case 'stage':   return { ic: <I.Check />,     cls: 'accent' };
    case 'done':    return { ic: <I.Check />,     cls: 'green' };
    case 'failed':  return { ic: <I.X />,         cls: 'red' };
    case 'paused':  return { ic: <I.Pause />,     cls: 'amber' };
    case 'running': return { ic: <I.Zap />,       cls: 'accent' };
    default:        return { ic: <I.Activity />,  cls: 'muted' };
  }
}

function mapEvent(e: ActivityEvent, jobs: UIJob[]): UIEvent {
  const jobMap = new Map(jobs.map(j => [j.id, j]));
  const job = e.job_id ? jobMap.get(e.job_id) : undefined;
  const et = e.event_type.toLowerCase();
  let kind: EventKind = 'other';
  if (et.includes('created')) kind = 'created';
  else if (et.includes('completed') || et.includes('done')) kind = 'done';
  else if (et.includes('failed')) kind = 'failed';
  else if (et.includes('paused')) kind = 'paused';
  else if (et.includes('started') || et.includes('processing')) kind = 'running';
  else if (et.includes('stage')) kind = 'stage';
  return {
    ts: new Date(e.created_at).getTime(),
    kind,
    jobId: e.job_id,
    fileName: job?.fileName ?? (e.job_id ? e.job_id.slice(0, 8) + '…' : ''),
    title: e.message,
  };
}

// ── Trend SVG line+area chart ────────────────────────────────────────────────
function TrendChart({ data, label }: { data: DailyTrend[]; label: string }) {
  if (!data.length) return <div className="trend-empty">No data yet</div>;

  const W = 560; const H = 90; const PAD = { t: 8, b: 28, l: 4, r: 4 };
  const iW = W - PAD.l - PAD.r;
  const iH = H - PAD.t - PAD.b;
  const maxVal = Math.max(1, ...data.map(d => d.total));

  const pts = data.map((d, i) => ({
    x: PAD.l + (i / (data.length - 1)) * iW,
    y: PAD.t + iH - (d.total / maxVal) * iH,
    d,
  }));

  const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L${pts[pts.length - 1].x.toFixed(1)},${(PAD.t + iH).toFixed(1)} L${PAD.l},${(PAD.t + iH).toFixed(1)} Z`;

  const tickEvery = Math.ceil(data.length / 6);
  const tickLabels = pts.filter((_, i) => i % tickEvery === 0 || i === data.length - 1);

  return (
    <div className="trend-chart-wrap">
      <div className="trend-label">{label}</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="trend-svg" preserveAspectRatio="none">
        <defs>
          <linearGradient id="trendGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.18" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0.01" />
          </linearGradient>
        </defs>
        <path d={areaPath} fill="url(#trendGrad)" />
        <path d={linePath} fill="none" stroke="var(--accent)" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round" />
        {pts.map((p, i) => p.d.total > 0 && (
          <circle key={i} cx={p.x} cy={p.y} r="2.5" fill="var(--accent)" />
        ))}
        {tickLabels.map((p, i) => (
          <text key={i} x={p.x} y={H - 6} textAnchor="middle" fontSize="9" fill="var(--muted-2)">
            {p.d.date.slice(5)}
          </text>
        ))}
      </svg>
    </div>
  );
}

// ── Cost trend SVG ───────────────────────────────────────────────────────────
function CostChart({ data }: { data: DailyTrend[] }) {
  if (!data.length) return null;
  const W = 560; const H = 70; const PAD = { t: 6, b: 20, l: 4, r: 4 };
  const iW = W - PAD.l - PAD.r;
  const iH = H - PAD.t - PAD.b;
  const maxVal = Math.max(0.0001, ...data.map(d => d.cost_usd));
  const pts = data.map((d, i) => ({
    x: PAD.l + (i / (data.length - 1)) * iW,
    y: PAD.t + iH - (d.cost_usd / maxVal) * iH,
    d,
  }));
  const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const areaPath = `${linePath} L${pts[pts.length - 1].x.toFixed(1)},${(PAD.t + iH).toFixed(1)} L${PAD.l},${(PAD.t + iH).toFixed(1)} Z`;
  return (
    <div className="trend-chart-wrap" style={{ marginTop: 8 }}>
      <div className="trend-label" style={{ color: 'var(--green)' }}>Daily spend (USD)</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="trend-svg" style={{ height: 70 }} preserveAspectRatio="none">
        <defs>
          <linearGradient id="costGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--green)" stopOpacity="0.18" />
            <stop offset="100%" stopColor="var(--green)" stopOpacity="0.01" />
          </linearGradient>
        </defs>
        <path d={areaPath} fill="url(#costGrad)" />
        <path d={linePath} fill="none" stroke="var(--green)" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />
      </svg>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────
export function Activity({ jobs, onOpenJob, onGoList }: ActivityProps) {
  const { isAdmin, isSuperAdmin } = useAuth();
  const [tab, setTab] = useState<Tab>('overview');
  const [eventFilter, setEventFilter] = useState('all');
  const [stats, setStats] = useState<ActivityStats | null>(null);
  const [backendEvents, setBackendEvents] = useState<ActivityEvent[]>([]);
  const [breakdown, setBreakdown] = useState<UserBreakdown[]>([]);
  const [trends, setTrends] = useState<DailyTrend[]>([]);

  const PAGE_SIZE = 20;
  const [deletedPage, setDeletedPage] = useState<DeletedJobsPage>({ total: 0, limit: PAGE_SIZE, offset: 0, items: [] });
  const [deletedOffset, setDeletedOffset] = useState(0);

  const fetchDeleted = useCallback((offset: number) => {
    conversionAPI.getDeletedJobs(PAGE_SIZE, offset).then(setDeletedPage).catch(() => {});
  }, []);

  useEffect(() => {
    const load = () => {
      conversionAPI.getActivityStats().then(setStats).catch(() => {});
      conversionAPI.getActivityEvents(200).then(setBackendEvents).catch(() => {});
      conversionAPI.getDailyTrends(30).then(setTrends).catch(() => {});
      if (isAdmin) conversionAPI.getUserBreakdown().then(setBreakdown).catch(() => {});
    };
    load();
    fetchDeleted(0);
    const interval = setInterval(load, 10_000);
    return () => clearInterval(interval);
  }, [isAdmin, fetchDeleted]);

  const allEvents = useMemo(() => backendEvents.map(e => mapEvent(e, jobs)), [backendEvents, jobs]);

  const filteredEvents = useMemo(() => {
    if (eventFilter === 'success') return allEvents.filter(e => e.kind === 'done' || e.kind === 'stage');
    if (eventFilter === 'running') return allEvents.filter(e => e.kind === 'running' || e.kind === 'created');
    if (eventFilter === 'error')   return allEvents.filter(e => e.kind === 'failed');
    return allEvents;
  }, [allEvents, eventFilter]);

  // 24h bar chart data
  const now = Date.now();
  const hourly = Array.from({ length: 24 }, (_, i) => {
    const from = now - (24 - i) * 3_600_000;
    const to = from + 3_600_000;
    return { idx: i, label: new Date(from).getHours(), count: allEvents.filter(e => e.ts >= from && e.ts < to).length };
  });
  const maxBar = Math.max(1, ...hourly.map(h => h.count));

  // KPIs
  const totalCost    = stats?.spend_all_time_usd ?? 0;
  const totalTokens  = stats?.total_tokens_all_time ?? jobs.reduce((s, j) => s + j.inputTokens + j.outputTokens, 0);
  const completed    = jobs.filter(j => j.status === 'done').length;
  const failed       = jobs.filter(j => j.status === 'failed').length;
  const successRate  = stats?.success_rate ?? (completed + failed > 0 ? (completed / (completed + failed)) * 100 : 0);
  const avgDuration  = stats?.avg_conversion_seconds ?? 0;
  const jobsToday    = stats?.jobs_today ?? 0;

  // Users tab derived
  const totalBreakdownSpend = breakdown.reduce((s, u) => s + u.total_spend_usd, 0) || 1;

  const tabs: { k: Tab; label: string; adminOnly?: boolean }[] = [
    { k: 'overview', label: 'Overview' },
    { k: 'users',    label: 'Users',   adminOnly: true },
    { k: 'events',   label: 'Events' },
    { k: 'deleted',  label: 'Deleted' },
  ];

  return (
    <div>
      {/* Page header */}
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Activity /></div>
          <div>
            <h1>Activity</h1>
            <div className="sub">Live usage stats, trends and event stream.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onGoList}>Open job list</button>
        </div>
      </div>

      {/* Tab bar */}
      <div className="act-tabs">
        {tabs.filter(t => !t.adminOnly || isAdmin).map(t => (
          <button key={t.k} className={`act-tab ${tab === t.k ? 'active' : ''}`} onClick={() => setTab(t.k)}>
            {t.label}
            {t.k === 'deleted' && deletedPage.total > 0 && (
              <span className="act-tab-badge">{deletedPage.total}</span>
            )}
          </button>
        ))}
      </div>

      {/* ── OVERVIEW ──────────────────────────────────────────────────────── */}
      {tab === 'overview' && (
        <>
          <div className="stat-row">
            <div className="kpi">
              <div className="kpi-icon blue"><I.Inbox /></div>
              <div>
                <div className="kpi-lbl">Jobs today</div>
                <div className="kpi-val">{jobsToday}</div>
                <div className="kpi-foot">{jobs.length} total</div>
              </div>
            </div>
            <div className="kpi">
              <div className="kpi-icon green"><I.TrendUp /></div>
              <div>
                <div className="kpi-lbl">Success rate</div>
                <div className="kpi-val">{successRate.toFixed(1)}<span className="kpi-unit">%</span></div>
                <div className="kpi-foot">{completed} done · {failed} failed</div>
              </div>
            </div>
            <div className="kpi">
              <div className="kpi-icon accent"><I.Clock /></div>
              <div>
                <div className="kpi-lbl">Avg conversion</div>
                <div className="kpi-val">{avgDuration.toFixed(1)}<span className="kpi-unit">s</span></div>
                <div className="kpi-foot">across completed runs</div>
              </div>
            </div>
            {isSuperAdmin && (
              <div className="kpi">
                <div className="kpi-icon coin"><I.Coin /></div>
                <div>
                  <div className="kpi-lbl">Spend (all time)</div>
                  <div className="kpi-val">{formatCost(totalCost)}</div>
                  <div className="kpi-foot">
                    {formatNum(totalTokens)} tokens
                    {(stats?.deleted_count ?? 0) > 0 && ' · incl. deleted'}
                  </div>
                </div>
              </div>
            )}
          </div>

          <div className="activity-grid">
            {/* 24h bar chart */}
            <div className="card chart-card">
              <div className="card-head">
                <div>
                  <div className="card-title">Activity · last 24 h</div>
                  <div className="card-sub">Events per hour</div>
                </div>
              </div>
              <div className="bar-chart">
                {hourly.map(h => (
                  <div className="bar-col" key={h.idx} title={`${h.count} events`}>
                    <div className="bar" style={{ height: (h.count / maxBar * 100) + '%' }}>
                      {h.count > 0 && <span className="bar-val">{h.count}</span>}
                    </div>
                    <div className="bar-lbl">{String(h.label).padStart(2, '0')}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* 30-day trend */}
            <div className="card chart-card">
              <div className="card-head">
                <div>
                  <div className="card-title">Jobs · last 30 days</div>
                  <div className="card-sub">Total jobs submitted per day</div>
                </div>
              </div>
              <div style={{ padding: '8px 16px 12px' }}>
                <TrendChart data={trends} label="Jobs per day" />
                {isSuperAdmin && <CostChart data={trends} />}
              </div>
            </div>
          </div>

          {/* Recent events preview */}
          <div className="card" style={{ marginTop: 20 }}>
            <div className="card-head">
              <div className="card-title">Recent events</div>
              <button className="btn btn-ghost btn-sm" onClick={() => setTab('events')}>See all →</button>
            </div>
            <div className="timeline">
              {allEvents.slice(0, 8).map((e, i) => {
                const { ic, cls } = eventIcon(e.kind);
                return (
                  <div key={i} className="tl-row" onClick={() => e.jobId && onOpenJob(e.jobId)}>
                    <div className={`tl-marker ${cls}`}>{ic}</div>
                    <div className="tl-body">
                      <div className="tl-head">
                        <span className="tl-title">{e.title}</span>
                        <span className="tl-time">{formatExactTime(e.ts)}</span>
                      </div>
                      <div className="tl-detail">
                        {e.jobId && <span className="mono tl-jid">{e.jobId.slice(0, 8)}</span>}
                        {e.fileName && <><span className="tl-sep">·</span><span className="tl-file">{e.fileName}</span></>}
                      </div>
                    </div>
                  </div>
                );
              })}
              {allEvents.length === 0 && (
                <div className="empty-state" style={{ padding: '24px' }}>
                  <div className="es-icon"><I.Inbox /></div>
                  <p>No events yet.</p>
                </div>
              )}
            </div>
          </div>
        </>
      )}

      {/* ── USERS (admin only) ────────────────────────────────────────────── */}
      {tab === 'users' && isAdmin && (
        <>
          {/* Spend bar chart */}
          {breakdown.some(u => u.total_spend_usd > 0) && (
            <div className="card" style={{ marginBottom: 20 }}>
              <div className="card-head">
                <div className="card-title">Spend by user</div>
                <div className="card-sub">Relative share of total spend</div>
              </div>
              <div className="act-spend-bars">
                {breakdown
                  .filter(u => u.total_spend_usd > 0)
                  .sort((a, b) => b.total_spend_usd - a.total_spend_usd)
                  .map(u => {
                    const pct = (u.total_spend_usd / totalBreakdownSpend) * 100;
                    const limitPct = u.spend_limit_usd ? Math.min(100, (u.total_spend_usd / u.spend_limit_usd) * 100) : null;
                    return (
                      <div key={u.user_id} className="act-spend-row">
                        <div className="act-spend-user">
                          <span className="avatar" style={{ width: 26, height: 26, fontSize: 11, flexShrink: 0 }}>
                            {u.username[0].toUpperCase()}
                          </span>
                          <span className="act-spend-name">{u.username}</span>
                        </div>
                        <div className="act-spend-bar-wrap">
                          <div className="act-spend-bar">
                            <div className="act-spend-fill" style={{ width: `${pct}%` }} />
                          </div>
                        </div>
                        <div className="act-spend-vals">
                          <span>{formatCost(u.total_spend_usd)}</span>
                          {u.spend_limit_usd && (
                            <span style={{ color: limitPct! >= 90 ? 'var(--red)' : 'var(--muted)', fontSize: 11 }}>
                              {' '}/ {formatCost(u.spend_limit_usd)} ({limitPct!.toFixed(0)}%)
                            </span>
                          )}
                        </div>
                      </div>
                    );
                  })}
              </div>
            </div>
          )}

          {/* Users table */}
          <div className="table-card">
            <div className="card-head" style={{ padding: '14px 16px' }}>
              <div className="card-title">{breakdown.length} users</div>
            </div>
            <div className="table-wrap">
              <table className="jobs">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Role</th>
                    <th style={{ textAlign: 'right' }}>Jobs</th>
                    <th style={{ textAlign: 'right' }}>Done</th>
                    <th style={{ textAlign: 'right' }}>Failed</th>
                    <th style={{ textAlign: 'right' }}>Today</th>
                    {isSuperAdmin && <th style={{ textAlign: 'right' }}>Tokens</th>}
                    {isSuperAdmin && <th style={{ textAlign: 'right' }}>Spend</th>}
                    <th>Last active</th>
                  </tr>
                </thead>
                <tbody>
                  {breakdown.map(u => (
                    <tr key={u.user_id} style={{ opacity: u.is_active ? 1 : 0.5 }}>
                      <td>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                          <span className="avatar" style={{ width: 28, height: 28, fontSize: 11, flexShrink: 0 }}>
                            {u.username[0].toUpperCase()}
                          </span>
                          <div>
                            <div style={{ fontWeight: 600, fontSize: 13 }}>{u.username}</div>
                            {!u.is_active && <div style={{ fontSize: 10, color: 'var(--red)' }}>Disabled</div>}
                          </div>
                        </div>
                      </td>
                      <td>
                        <span className={`status-badge ${u.role === 'admin' ? 'running' : 'done'}`}>{u.role}</span>
                      </td>
                      <td style={{ textAlign: 'right', fontWeight: 600 }}>{u.total_jobs}</td>
                      <td style={{ textAlign: 'right', color: 'var(--green)' }}>{u.completed_jobs}</td>
                      <td style={{ textAlign: 'right', color: u.failed_jobs > 0 ? 'var(--red)' : 'var(--muted)' }}>{u.failed_jobs}</td>
                      <td style={{ textAlign: 'right' }}>{u.jobs_today}</td>
                      {isSuperAdmin && <td style={{ textAlign: 'right', fontSize: 12 }}>{formatNum(u.total_tokens)}</td>}
                      {isSuperAdmin && (
                        <td style={{ textAlign: 'right', fontWeight: 600 }}>
                          <div>{formatCost(u.total_spend_usd)}</div>
                          {u.spend_limit_usd && u.role !== 'user' && (
                            <div style={{ fontSize: 10, color: 'var(--muted)', fontWeight: 400 }}>
                              of {formatCost(u.spend_limit_usd)}
                            </div>
                          )}
                        </td>
                      )}
                      <td style={{ fontSize: 12, color: 'var(--muted)' }}>
                        {u.last_active_at ? formatRelative(new Date(u.last_active_at).getTime()) : '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* ── EVENTS ───────────────────────────────────────────────────────── */}
      {tab === 'events' && (
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">Event stream</div>
              <div className="card-sub">{filteredEvents.length} of {allEvents.length} events</div>
            </div>
            <div className="filter-chips">
              {[
                { k: 'all',     l: 'All' },
                { k: 'running', l: 'Running' },
                { k: 'success', l: 'Success' },
                { k: 'error',   l: 'Errors' },
              ].map(o => (
                <button key={o.k} className={`chip ${eventFilter === o.k ? 'active' : ''}`}
                  onClick={() => setEventFilter(o.k)}>
                  {o.l}
                </button>
              ))}
            </div>
          </div>
          <div className="timeline">
            {filteredEvents.length === 0 ? (
              <div className="empty-state" style={{ padding: '30px 16px' }}>
                <div className="es-icon"><I.Inbox /></div>
                <h3>No matching events</h3>
                <p>Try a different filter.</p>
              </div>
            ) : (
              filteredEvents.slice(0, 100).map((e, i) => {
                const { ic, cls } = eventIcon(e.kind);
                return (
                  <div key={i} className="tl-row" onClick={() => e.jobId && onOpenJob(e.jobId)}>
                    <div className={`tl-marker ${cls}`}>{ic}</div>
                    <div className="tl-body">
                      <div className="tl-head">
                        <span className="tl-title">{e.title}</span>
                        <span className="tl-time">{formatExactTime(e.ts)}</span>
                      </div>
                      <div className="tl-detail">
                        {e.jobId && <span className="mono tl-jid">{e.jobId}</span>}
                        {e.jobId && e.fileName && <span className="tl-sep">·</span>}
                        {e.fileName && <span className="tl-file">{e.fileName}</span>}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* ── DELETED ──────────────────────────────────────────────────────── */}
      {tab === 'deleted' && (
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">Deleted jobs</div>
              <div className="card-sub">
                {deletedPage.total} job{deletedPage.total !== 1 ? 's' : ''} · total cost {formatCost(stats?.deleted_spend_usd ?? 0)}
              </div>
            </div>
            {deletedPage.total > PAGE_SIZE && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13 }}>
                <span style={{ color: 'var(--muted)' }}>
                  {deletedOffset + 1}–{Math.min(deletedOffset + PAGE_SIZE, deletedPage.total)} of {deletedPage.total}
                </span>
                <button className="btn btn-ghost btn-sm" disabled={deletedOffset === 0}
                  onClick={() => { setDeletedOffset(p => p - PAGE_SIZE); fetchDeleted(deletedOffset - PAGE_SIZE); }}>
                  ← Prev
                </button>
                <button className="btn btn-ghost btn-sm" disabled={deletedOffset + PAGE_SIZE >= deletedPage.total}
                  onClick={() => { setDeletedOffset(p => p + PAGE_SIZE); fetchDeleted(deletedOffset + PAGE_SIZE); }}>
                  Next →
                </button>
              </div>
            )}
          </div>
          {deletedPage.total === 0 ? (
            <div className="empty-state" style={{ padding: '36px' }}>
              <div className="es-icon"><I.Inbox /></div>
              <h3>No deleted jobs</h3>
              <p>Deleted jobs appear here.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table className="jobs">
                <thead>
                  <tr>
                    <th>File</th>
                    <th>Job ID</th>
                    <th>Status</th>
                    {isAdmin && <th>Deleted by</th>}
                    <th>Cost</th>
                    <th>Tokens</th>
                    <th>Deleted</th>
                  </tr>
                </thead>
                <tbody>
                  {deletedPage.items.map((j: DeletedJobSummary) => (
                    <tr key={j.job_id} style={{ opacity: 0.7 }}>
                      <td>
                        <div className="file-cell">
                          <div className="file-icon"><span className="ext">XML</span></div>
                          <div className="meta">
                            <div className="name" title={j.input_filename}>{j.input_filename}</div>
                          </div>
                        </div>
                      </td>
                      <td><span className="mono" style={{ fontSize: 11 }}>{j.job_id}</span></td>
                      <td>
                        <div className={`status-badge ${j.status === 'completed' ? 'done' : j.status}`}>
                          <span className="sb-dot" />{j.status}
                        </div>
                      </td>
                      {isAdmin && (
                        <td>
                          {j.deleted_by ? (
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                              <span className="avatar" style={{ width: 22, height: 22, fontSize: 10, flexShrink: 0 }}>
                                {j.deleted_by[0].toUpperCase()}
                              </span>
                              <span style={{ fontSize: 12, fontWeight: 600 }}>{j.deleted_by}</span>
                            </div>
                          ) : (
                            <span style={{ color: 'var(--muted-2)', fontSize: 12 }}>—</span>
                          )}
                        </td>
                      )}
                      <td>{formatCost(j.cost_usd)}</td>
                      <td>{formatNum(j.total_tokens)}</td>
                      <td style={{ fontSize: 12, color: 'var(--muted)', whiteSpace: 'nowrap' }}>
                        {formatExactTime(new Date(j.deleted_at).getTime())}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
