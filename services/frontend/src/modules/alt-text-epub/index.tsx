/**
 * Alt Text ePUB Module
 *
 * AI-powered alt text generation for ePUB images.
 * This module mirrors the CccMetadataModule architecture:
 *   - App-level routing via route / onRouteChange props
 *   - App-level toast notifications via onToast prop
 *   - ToolLanding for the landing page
 *   - Full table-based jobs list + JobDrawer
 *   - Proper settings page (settings-grid)
 */
import { useState, useEffect, useRef, useCallback } from 'react';
import { altTextEpubApi, type EpubJobResponse, type EpubJobStatus, type EpubConfig } from '../../services/altTextEpubApi';
import { I } from '../../components/icons';
import { ToolLanding } from '../../components/ToolLanding';
import { ALT_TEXT_MODELS, formatModelOption, findModel } from '../../utils/models';

export type EpubRoute = 'landing' | 'upload' | 'list' | 'activity' | 'settings';

interface StoredJob {
  job_id: string;
  filename: string;
  status: EpubJobStatus;
  created_at: string;
  error?: string | null;
}

const STORAGE_KEY = 'atepub_jobs';

function loadStoredJobs(): StoredJob[] {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]');
  } catch {
    return [];
  }
}

function saveStoredJobs(jobs: StoredJob[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
}

interface AltTextEpubModuleProps {
  route: EpubRoute;
  onRouteChange: (r: EpubRoute) => void;
  onToast: (msg: string, kind?: string) => void;
}

export function AltTextEpubModule({ route, onRouteChange, onToast }: AltTextEpubModuleProps) {
  const [jobs, setJobs] = useState<StoredJob[]>(loadStoredJobs);
  const [openId, setOpenId] = useState<string | null>(null);

  // Persist to localStorage whenever jobs change
  useEffect(() => {
    saveStoredJobs(jobs);
  }, [jobs]);

  const refreshJobs = useCallback(async () => {
    const active = jobs.filter(j => j.status === 'queued' || j.status === 'processing');
    if (active.length === 0) return;
    const updates = await Promise.allSettled(
      active.map(j => altTextEpubApi.getJob(j.job_id))
    );
    setJobs(prev => {
      const updated = [...prev];
      active.forEach((job, i) => {
        const result = updates[i];
        if (result.status === 'fulfilled') {
          const idx = updated.findIndex(j => j.job_id === job.job_id);
          if (idx !== -1) {
            updated[idx] = {
              ...updated[idx],
              status: result.value.status,
              error: result.value.error ?? null,
            };
          }
        }
      });
      return updated;
    });
  }, [jobs]);

  // Poll active jobs every 4 s
  useEffect(() => {
    const hasActive = jobs.some(j => j.status === 'queued' || j.status === 'processing');
    if (!hasActive) return;
    const id = setInterval(refreshJobs, 4000);
    return () => clearInterval(id);
  }, [jobs, refreshJobs]);

  // Esc to close drawer
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpenId(null); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, []);

  function handleJobCreated(job: EpubJobResponse, filename: string) {
    const stored: StoredJob = {
      job_id: job.job_id,
      filename,
      status: job.status,
      created_at: new Date().toISOString(),
      error: null,
    };
    onToast(`Job ${job.job_id.slice(0, 14)}… queued`, 'success');
    onRouteChange('list');
    setJobs(prev => [stored, ...prev]);
  }

  const handleDelete = useCallback(async (id: string) => {
    try {
      await altTextEpubApi.deleteJob(id);
      setJobs(prev => prev.filter(j => j.job_id !== id));
      if (openId === id) setOpenId(null);
      onToast('Job deleted', 'success');
    } catch {
      onToast('Delete failed', 'error');
    }
  }, [openId, setJobs, onToast]);

  function handleOpenJob(id: string) {
    setOpenId(id);
    if (route !== 'list') onRouteChange('list');
  }

  const openJob = openId ? jobs.find(j => j.job_id === openId) ?? null : null;

  return (
    <>
      {route === 'landing' && (
        <ToolLanding
          title="Alt Text ePUB"
          subtitle="AI-powered short + long alt text generation for ePUB images, with optional S3 storage and Excel reports."
          onStart={() => onRouteChange('upload')}
          onJobs={() => onRouteChange('list')}
          onActivity={() => onRouteChange('list')}
          onSettings={() => onRouteChange('settings')}
          startLabel="Start a new job"
          startDesc="Upload a single ePUB or a ZIP of ePUBs. Images and surrounding context are extracted and captioned."
          startBadges={['ePUB', 'ZIP']}
          jobsLabel="View all jobs"
          jobsDesc="Track running jobs, download Excel reports, retry failures."
          jobCount={jobs.length}
          activityDesc="See progress and live status across every ePUB job in the browser."
          settingsDesc="Pick generation + review models, length limits, worker count and S3 defaults."
          infoItems={[
            { icon: <I.Check />,    text: 'Per-image short + long alt text' },
            { icon: <I.Zap />,      text: 'Optional S3 upload and Excel export' },
            { icon: <I.Activity />, text: 'Supports ePUB 2 and ePUB 3' },
          ]}
        />
      )}
      {route === 'upload' && (
        <EpubUpload
          onJobCreated={handleJobCreated}
          onError={msg => onToast(msg, 'error')}
          onBack={() => onRouteChange('landing')}
        />
      )}
      {(route === 'list' || route === 'activity') && (
        <EpubJobsList
          jobs={jobs}
          onOpen={handleOpenJob}
          onRefresh={refreshJobs}
          onNewJob={() => onRouteChange('upload')}
          onBack={() => onRouteChange('landing')}
          onDelete={handleDelete}
        />
      )}
      {route === 'settings' && (
        <EpubSettings
          onToast={onToast}
          onBack={() => onRouteChange('landing')}
        />
      )}

      {/* Slide-over job detail */}
      {openJob && (
        <EpubJobDrawer
          job={openJob}
          onClose={() => setOpenId(null)}
          onDelete={handleDelete}
        />
      )}
    </>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Upload Form — matches ICC Upload pattern (centered, page-head)
// ─────────────────────────────────────────────────────────────────────────────

function EpubUpload({
  onJobCreated,
  onError,
  onBack,
}: {
  onJobCreated: (job: EpubJobResponse, filename: string) => void;
  onError: (msg: string) => void;
  onBack: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pickFile(f: File) {
    const ext = f.name.split('.').pop()?.toLowerCase();
    if (ext !== 'epub' && ext !== 'zip') {
      setFileError('Only .epub and .zip files are accepted.');
      setFile(null);
      return;
    }
    setFileError(null);
    setFile(f);
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) pickFile(f);
  }

  async function submit() {
    if (!file || submitting) return;
    setSubmitting(true);
    try {
      const job = await altTextEpubApi.submitGenerate(file);
      onJobCreated(job, file.name);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ??
        'Failed to submit job.';
      onError(msg);
    } finally {
      setSubmitting(false);
    }
  }

  function formatSize(bytes: number) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  const isZip = file?.name.toLowerCase().endsWith('.zip') ?? false;

  return (
    <div className="upload-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Book /></div>
          <div>
            <h1>Start a new ePUB job</h1>
            <div className="sub">Upload an ePUB or ZIP — images will be captioned and packaged into a report.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Cancel</button>
        </div>
      </div>

      {/* File dropzone */}
      <div
        className={`dropzone ${dragging ? 'dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        style={{ cursor: 'pointer' }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".epub,application/epub+zip,.zip,application/zip,application/x-zip-compressed"
          style={{ display: 'none' }}
          onChange={(e) => { if (e.target.files?.[0]) pickFile(e.target.files[0]); e.target.value = ''; }}
        />
        <div className="dz-icon"><I.Upload /></div>

        {!file ? (
          <>
            <h3>Drop an ePUB or ZIP file here, or click to browse</h3>
            <p>Single ePUB or ZIP containing multiple ePUBs · up to 500 MB</p>
            {fileError && (
              <p style={{ color: 'var(--red)', fontWeight: 600, marginTop: 8 }}>{fileError}</p>
            )}
            <div className="formats">
              <span className="fmt-pill">EPUB</span>
              <span className="fmt-pill">ZIP</span>
            </div>
          </>
        ) : (
          <>
            <h3 style={{ color: 'var(--accent-600)' }}>{file.name}</h3>
            <p>{formatSize(file.size)} · {isZip ? 'ZIP' : 'ePUB'} · ready to process</p>
            <button
              className="btn btn-ghost btn-sm"
              onClick={(e) => { e.stopPropagation(); setFile(null); }}
              style={{ marginTop: 8 }}
            >
              Choose different file
            </button>
          </>
        )}
      </div>

      {/* Pipeline steps */}
      <div className="atpdf-pipeline-steps" style={{ marginTop: 16 }}>
        <div className="atpdf-step"><span className="atpdf-step-num">1</span> Extract images &amp; context from ePUB(s)</div>
        <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
        <div className="atpdf-step"><span className="atpdf-step-num">2</span> Upload to S3 <span className="atpdf-step-opt">(if configured)</span></div>
        <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
        <div className="atpdf-step"><span className="atpdf-step-num">3</span> Generate alt text via AI</div>
        <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
        <div className="atpdf-step"><span className="atpdf-step-num">4</span> Create Excel report</div>
      </div>

      <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 20 }}>
        <button className="btn btn-secondary" onClick={onBack}>Back</button>
        <button
          className="btn btn-primary btn-lg"
          onClick={() => submit()}
          disabled={!file || submitting}
          style={{ opacity: file ? 1 : 0.5 }}
        >
          {submitting ? (
            <>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ animation: 'spin 0.8s linear infinite' }}>
                <path d="M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" opacity="0.25"/><path d="M21 12a9 9 0 0 1-9 9" strokeLinecap="round"/>
              </svg>
              Submitting…
            </>
          ) : (
            <><I.PlaySm /> Start job</>
          )}
        </button>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Jobs List — matches ICC JobsList pattern (table + filters + search)
// ─────────────────────────────────────────────────────────────────────────────

function EpubJobsList({
  jobs,
  onOpen,
  onRefresh,
  onNewJob,
  onBack,
  onDelete,
}: {
  jobs: StoredJob[];
  onOpen: (id: string) => void;
  onRefresh: () => Promise<void>;
  onNewJob: () => void;
  onBack: () => void;
  onDelete: (id: string) => void;
}) {
  const [statusFilter, setStatusFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);

  function handleRefresh() {
    setLoading(true);
    onRefresh().finally(() => setLoading(false));
  }

  const counts: Record<string, number> = { all: jobs.length };
  jobs.forEach(j => { counts[j.status] = (counts[j.status] ?? 0) + 1; });

  const filtered = jobs.filter(j => {
    if (statusFilter !== 'all' && j.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      if (
        !j.job_id.toLowerCase().includes(q) &&
        !j.filename.toLowerCase().includes(q)
      ) return false;
    }
    return true;
  });

  return (
    <div>
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.List /></div>
          <div>
            <h1>ePUB Jobs</h1>
            <div className="sub">Live status, downloads and retries for every Alt Text ePUB run · auto-refreshing</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onBack}>Back to home</button>
          <button className="btn btn-primary" onClick={onNewJob}>
            <I.Plus /> New job
          </button>
        </div>
      </div>

      {/* Filter bar */}
      <div className="jobs-bar">
        <div className="jobs-filters">
          <div className="filter-chips">
            {[
              { k: 'all',        label: 'All' },
              { k: 'processing', label: 'Processing' },
              { k: 'queued',     label: 'Queued' },
              { k: 'done',       label: 'Done' },
              { k: 'error',      label: 'Error' },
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
        </div>
        <div className="search-box">
          <I.Search />
          <input
            type="text"
            placeholder="Search file name or job ID"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          {search && <button className="copy-btn" onClick={() => setSearch('')}><I.X /></button>}
        </div>
      </div>

      {/* Table */}
      <div className="table-card">
        {filtered.length === 0 ? (
          <div className="empty-state">
            <div className="es-icon"><I.Inbox /></div>
            <h3>No jobs match this filter</h3>
            <p>Try a different status or search term, or start a new job.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="jobs" style={{ minWidth: 600 }}>
              <thead>
                <tr>
                  <th>File</th>
                  <th>Job ID</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th style={{ textAlign: 'right', width: 146 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(job => (
                  <tr key={job.job_id} onClick={() => onOpen(job.job_id)} style={{ cursor: 'pointer' }}>
                    <td>
                      <div className="file-cell">
                        <div className="file-icon"><span className="ext">EPUB</span></div>
                        <div className="meta">
                          <div className="name" title={job.filename}>{job.filename}</div>
                        </div>
                      </div>
                    </td>
                    <td className="jobid" style={{ fontSize: 11 }}>
                      {job.job_id.slice(0, 12)}…
                    </td>
                    <td>
                      <span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span>
                    </td>
                    <td style={{ fontSize: 12, color: 'var(--muted)', whiteSpace: 'nowrap' }}>
                      {formatDate(job.created_at)}
                    </td>
                    <td onClick={e => e.stopPropagation()}>
                      <div className="actions-cell">
                        {job.status === 'done' && (
                          <a
                            href={altTextEpubApi.downloadUrl(job.job_id)}
                            download
                            className="icon-btn primary"
                            title="Download Report"
                            onClick={e => e.stopPropagation()}
                          >
                            <I.Download />
                          </a>
                        )}
                        <DeleteBtn jobId={job.job_id} onDelete={onDelete} />
                        <button className="icon-btn" title="View details" onClick={() => onOpen(job.job_id)}>
                          <I.Eye />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div style={{ marginTop: 12, color: 'var(--muted)', fontSize: 12, display: 'flex', alignItems: 'center', gap: 8 }}>
        Showing <strong>{filtered.length}</strong> of {jobs.length} job{jobs.length === 1 ? '' : 's'} ·
        click any row to see full detail · <span className="kbd">Esc</span> to close
        <button className="atpdf-icon-btn" onClick={handleRefresh} title="Refresh" disabled={loading} style={{ marginLeft: 'auto' }}>
          <I.Retry width={14} height={14} className={loading ? 'spinning' : ''} />
        </button>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Job Drawer — slide-over detail panel for a single ePUB job
// ─────────────────────────────────────────────────────────────────────────────

function EpubJobDrawer({
  job,
  onClose,
  onDelete,
}: {
  job: StoredJob;
  onClose: () => void;
  onDelete: (id: string) => void;
}) {
  return (
    <>
      <div className="drawer-mask" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <div className="file-icon"><span className="ext">EPUB</span></div>
          <div className="meta-block">
            <h2>{job.filename}</h2>
            <div className="sub">
              <span className="mono">{job.job_id}</span> · epub
            </div>
            <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
              <span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span>
              {job.status === 'done' && (
                <a href={altTextEpubApi.downloadUrl(job.job_id)} download className="btn btn-primary btn-sm"
                  onClick={e => e.stopPropagation()}>
                  <I.Download /> Download Report
                </a>
              )}
              <span style={{ fontSize: 12, color: 'var(--muted)' }}>Created {formatDate(job.created_at)}</span>
              <DrawerDeleteBtn jobId={job.job_id} onDelete={onDelete} onClose={onClose} />
            </div>
          </div>
          <button className="close" onClick={onClose}><I.X /></button>
        </div>


        <div className="drawer-body">
          {/* Error */}
          {job.error && (
            <section>
              <h4>Error</h4>
              <div style={{
                background: 'var(--red-50)', border: '1px solid color-mix(in oklab, var(--red) 20%, var(--border))',
                borderRadius: 10, padding: '12px 14px', color: 'var(--red)', fontSize: 12.5,
                fontFamily: "'JetBrains Mono', monospace",
              }}>{job.error}</div>
            </section>
          )}

          {/* Downloads */}
          {job.status === 'done' && (
            <section>
              <h4>Downloads</h4>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <a href={altTextEpubApi.downloadUrl(job.job_id)} download className="atpdf-dl-btn atpdf-dl-excel">
                  <I.Download /> Download Report
                </a>
              </div>
            </section>
          )}

          {/* Summary */}
          <section>
            <h4>Summary</h4>
            <div className="stat-grid">
              <div className="stat"><div className="lbl">Status</div><div className="val">{job.status}</div></div>
              <div className="stat"><div className="lbl">File</div><div className="val" style={{ fontSize: 13 }}>{job.filename}</div></div>
              <div className="stat"><div className="lbl">Created</div><div className="val" style={{ fontSize: 13 }}>{formatDate(job.created_at)}</div></div>
            </div>
          </section>

          {/* Processing indicator */}
          {(job.status === 'queued' || job.status === 'processing') && (
            <section>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '16px 0', color: 'var(--muted)' }}>
                <span className="atpdf-spinner" style={{ borderColor: 'var(--border)', borderTopColor: 'var(--accent)' }} />
                Processing ePUB — this may take a few minutes…
              </div>
            </section>
          )}
        </div>
      </div>
    </>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Settings — matches ICC Settings pattern (settings-grid)
// ─────────────────────────────────────────────────────────────────────────────

function EpubSettings({
  onToast,
  onBack,
}: {
  onToast: (msg: string, kind?: string) => void;
  onBack: () => void;
}) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState<EpubConfig | null>(null);

  useEffect(() => {
    altTextEpubApi.getConfig()
      .then(c => setDraft(c))
      .catch(() => onToast('Could not load config — is the service running?', 'error'))
      .finally(() => setLoading(false));
  }, [onToast]);

  async function save() {
    if (!draft) return;
    setSaving(true);
    try {
      await altTextEpubApi.updateConfig(draft);
      onToast('Config saved.', 'success');
    } catch {
      onToast('Failed to save config.', 'error');
    } finally {
      setSaving(false);
    }
  }

  function patch(updates: Partial<EpubConfig>) {
    setDraft(prev => prev ? { ...prev, ...updates } : prev);
  }

  if (loading) {
    return (
      <div className="settings-wrap">
        <div className="atpdf-config-loading"><span className="atpdf-spinner" /> Loading config…</div>
      </div>
    );
  }
  if (!draft) {
    return (
      <div className="settings-wrap">
        <div className="atpdf-config-loading">Service unavailable — start the epub-alt-text container first.</div>
      </div>
    );
  }

  return (
    <div className="settings-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Settings /></div>
          <div>
            <h1>Settings</h1>
            <div className="sub">Models, length limits, workers and S3 defaults for the Alt Text ePUB pipeline.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Back</button>
          <button className="btn btn-primary" onClick={save} disabled={saving} style={{ opacity: 1 }}>
            {saving ? 'Saving…' : <><I.Check /> Save config</>}
          </button>
        </div>
      </div>

      <div className="settings-grid">
        <aside className="settings-nav">
          <a href="#model" className="active">Model</a>
          <a href="#length">Length constraints</a>
          <a href="#s3">S3</a>
        </aside>

        <div className="settings-content">
          <section id="model" className="config-panel">
            <div className="section-title">Model</div>
            <div className="row">
              <div>
                <label>Generation model</label>
                <div className="desc">Used to generate the initial short + long alt text per image.</div>
              </div>
              <select value={draft.generation_model} onChange={e => patch({ generation_model: e.target.value })}>
                {ALT_TEXT_MODELS.map(m => <option key={m.id} value={m.id}>{formatModelOption(m)}</option>)}
                {!ALT_TEXT_MODELS.some(m => m.id === draft.generation_model) && (
                  <option value={draft.generation_model}>Custom: {draft.generation_model}</option>
                )}
              </select>
            </div>
            <div className="row">
              <div>
                <label>Review model</label>
                <div className="desc">Refines generated text against the brief and length limits.</div>
              </div>
              <select value={draft.review_model} onChange={e => patch({ review_model: e.target.value })}>
                {ALT_TEXT_MODELS.map(m => <option key={m.id} value={m.id}>{formatModelOption(m)}</option>)}
                {!ALT_TEXT_MODELS.some(m => m.id === draft.review_model) && (
                  <option value={draft.review_model}>Custom: {draft.review_model}</option>
                )}
              </select>
            </div>
            <div className="row">
              <div>
                <label>Alt workers</label>
                <div className="desc">Parallel image-captioning workers per job.</div>
              </div>
              <input type="number" min={1} max={64} value={draft.alt_workers}
                onChange={e => patch({ alt_workers: Number(e.target.value) })} />
            </div>
            <div className="row" style={{ borderBottom: 'none' }}>
              <div style={{ flex: 1 }}>
                <CostHint modelIds={[draft.generation_model, draft.review_model]} />
              </div>
            </div>
          </section>

          <section id="length" className="config-panel">
            <div className="section-title">Length constraints</div>
            <div className="row">
              <div><label>Short min words</label></div>
              <input type="number" min={1} value={draft.short_min_words}
                onChange={e => patch({ short_min_words: Number(e.target.value) })} />
            </div>
            <div className="row">
              <div><label>Short max words</label></div>
              <input type="number" min={1} value={draft.short_max_words}
                onChange={e => patch({ short_max_words: Number(e.target.value) })} />
            </div>
            <div className="row">
              <div><label>Long max words</label></div>
              <input type="number" min={1} value={draft.long_max_words}
                onChange={e => patch({ long_max_words: Number(e.target.value) })} />
            </div>
          </section>

          <section id="s3" className="config-panel">
            <div className="section-title">S3</div>
            <div className="row">
              <div>
                <label>S3 bucket</label>
                <div className="desc">Default destination bucket for uploaded images.</div>
              </div>
              <input type="text" value={draft.s3_bucket}
                onChange={e => patch({ s3_bucket: e.target.value })} />
            </div>
            <div className="row">
              <div>
                <label>AWS region</label>
                <div className="desc">Region where the bucket lives (e.g. <code>us-east-1</code>).</div>
              </div>
              <input type="text" value={draft.aws_region}
                onChange={e => patch({ aws_region: e.target.value })} />
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Helpers
// ─────────────────────────────────────────────────────────────────────────────

function formatDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function CostHint({ modelIds }: { modelIds: string[] }) {
  const seen = new Set<string>();
  const lines = modelIds
    .filter(id => { if (seen.has(id)) return false; seen.add(id); return true; })
    .map(id => ({ id, info: findModel(id) }))
    .filter(x => x.info);
  if (lines.length === 0) return null;
  return (
    <div className="atpdf-cost-hint">
      <I.Coin width={12} height={12} />
      <span>
        {lines.map(({ info }, i) => (
          <span key={info!.id}>
            {i > 0 && ' · '}
            <strong>{info!.name}</strong> ${info!.inRate.toFixed(2)}/M in · ${info!.outRate.toFixed(2)}/M out
          </span>
        ))}
      </span>
    </div>
  );
}

function DeleteBtn({ jobId, onDelete }: { jobId: string; onDelete: (id: string) => void }) {
  const [confirming, setConfirming] = useState(false);
  return (
    <div className="delete-btn-wrap" onClick={e => e.stopPropagation()}>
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

