/**
 * Alt Text PDF Module
 *
 * AI-powered alt text generation for PDF images.
 * This module mirrors the CccMetadataModule architecture:
 *   - App-level routing via route / onRouteChange props
 *   - App-level toast notifications via onToast prop
 *   - ToolLanding for the landing page
 *   - Full table-based jobs list + JobDrawer
 *   - Proper settings page (settings-grid)
 */
import { useState, useEffect, useRef, useCallback } from 'react';
import { altTextApi, type AltTextJobSummary, type AltTextJobDetail, type AppConfig, type PipelineMode } from '../../services/altTextApi';
import { I } from '../../components/icons';
import { ToolLanding } from '../../components/ToolLanding';
import { ALT_TEXT_MODELS, formatModelOption, findModel } from '../../utils/models';

export type PdfRoute = 'landing' | 'upload' | 'list' | 'activity' | 'settings';

interface AltTextPdfModuleProps {
  route: PdfRoute;
  onRouteChange: (r: PdfRoute) => void;
  onToast: (msg: string, kind?: string) => void;
}

export function AltTextPdfModule({ route, onRouteChange, onToast }: AltTextPdfModuleProps) {
  const [jobs, setJobs] = useState<AltTextJobSummary[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);

  const refreshJobs = useCallback(async () => {
    try {
      const data = await altTextApi.listJobs();
      setJobs(data.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()));
    } catch {
      // silent — service may not be running
    }
  }, []);

  // Initial fetch + poll active jobs
  useEffect(() => {
    refreshJobs();
  }, [refreshJobs]);

  useEffect(() => {
    const hasActive = jobs.some(j => j.status === 'pending' || j.status === 'running');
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

  function handleJobCreated(job: AltTextJobDetail) {
    onToast(`Job ${job.job_id.slice(0, 14)}… queued`, 'success');
    onRouteChange('list');
    setJobs(prev => [job, ...prev]);
    setTimeout(() => refreshJobs(), 1500);
  }

  const handleDelete = useCallback(async (id: string) => {
    try {
      await altTextApi.deleteJob(id);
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
          title="Alt Text PDF"
          subtitle="AI-powered short + long alt text generation for PDF images, with optional S3 storage and Excel reports."
          onStart={() => onRouteChange('upload')}
          onJobs={() => onRouteChange('list')}
          onActivity={() => onRouteChange('list')}
          onSettings={() => onRouteChange('settings')}
          startLabel="Start a new job"
          startDesc="Upload a single PDF or a ZIP of PDFs. Images are extracted, captioned and packaged into an Excel report."
          startBadges={['PDF', 'ZIP', 'Standard', 'Bilingual']}
          jobsLabel="View all jobs"
          jobsDesc="Inspect running jobs, download Excel/JSON reports, retry failures or remove old runs."
          jobCount={jobs.length}
          activityDesc="See progress, image counts and live logs across every PDF job."
          settingsDesc="Pick generation / review / translation models, length limits and S3 defaults."
          infoItems={[
            { icon: <I.Check />,    text: 'Per-image short + long alt text' },
            { icon: <I.Zap />,      text: 'Optional S3 upload and Excel export' },
            { icon: <I.Activity />, text: 'Bilingual (Italian + English) mode' },
          ]}
        />
      )}
      {route === 'upload' && (
        <PdfUpload
          onJobCreated={handleJobCreated}
          onError={msg => onToast(msg, 'error')}
          onBack={() => onRouteChange('landing')}
        />
      )}
      {(route === 'list' || route === 'activity') && (
        <PdfJobsList
          jobs={jobs}
          onOpen={handleOpenJob}
          onRefresh={refreshJobs}
          onNewJob={() => onRouteChange('upload')}
          onBack={() => onRouteChange('landing')}
          onDelete={handleDelete}
        />
      )}
      {route === 'settings' && (
        <PdfSettings
          onToast={onToast}
          onBack={() => onRouteChange('landing')}
        />
      )}

      {/* Slide-over job detail */}
      {openJob && (
        <PdfJobDrawer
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

function PdfUpload({
  onJobCreated,
  onError,
  onBack,
}: {
  onJobCreated: (job: AltTextJobDetail) => void;
  onError: (msg: string) => void;
  onBack: () => void;
}) {
  const [mode, setMode] = useState<PipelineMode>('standard');
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  function pickFile(f: File) {
    const ext = f.name.split('.').pop()?.toLowerCase();
    if (ext !== 'pdf' && ext !== 'zip') {
      setFileError('Only .pdf and .zip files are accepted.');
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

  async function submit(e?: React.FormEvent) {
    if (e) e.preventDefault();
    if (!file || submitting) return;
    setSubmitting(true);
    try {
      const job = await altTextApi.submitUpload(file, mode);
      onJobCreated(job);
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
          <div className="icon-bubble"><I.FileText /></div>
          <div>
            <h1>Start a new PDF job</h1>
            <div className="sub">Upload a PDF or ZIP — images will be captioned and packaged into a report.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Cancel</button>
        </div>
      </div>

      {/* Pipeline mode */}
      <div style={{ marginBottom: 20 }}>
        <label style={{ fontWeight: 600, fontSize: 14, display: 'block', marginBottom: 8 }}>Pipeline mode</label>
        <div className="atpdf-mode-row">
          <button
            type="button"
            className={`atpdf-mode-btn ${mode === 'standard' ? 'active' : ''}`}
            onClick={() => setMode('standard')}
          >
            <strong>Standard</strong>
            <span>English — short + long alt text</span>
          </button>
          <button
            type="button"
            className={`atpdf-mode-btn ${mode === 'bilingual' ? 'active' : ''}`}
            onClick={() => setMode('bilingual')}
          >
            <strong>Bilingual</strong>
            <span>Italian + English (short + long)</span>
          </button>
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
          accept=".pdf,application/pdf,.zip,application/zip,application/x-zip-compressed"
          style={{ display: 'none' }}
          onChange={(e) => { if (e.target.files?.[0]) pickFile(e.target.files[0]); e.target.value = ''; }}
        />
        <div className="dz-icon"><I.Upload /></div>

        {!file ? (
          <>
            <h3>Drop a PDF or ZIP file here, or click to browse</h3>
            <p>Single PDF or ZIP containing multiple PDFs · up to 500 MB</p>
            {fileError && (
              <p style={{ color: 'var(--red)', fontWeight: 600, marginTop: 8 }}>{fileError}</p>
            )}
            <div className="formats">
              <span className="fmt-pill">PDF</span>
              <span className="fmt-pill">ZIP</span>
            </div>
          </>
        ) : (
          <>
            <h3 style={{ color: 'var(--accent-600)' }}>{file.name}</h3>
            <p>{formatSize(file.size)} · {isZip ? 'ZIP' : 'PDF'} · ready to process</p>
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
        <div className="atpdf-step"><span className="atpdf-step-num">1</span> Extract images from PDF(s)</div>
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

function PdfJobsList({
  jobs,
  onOpen,
  onRefresh,
  onNewJob,
  onBack,
  onDelete,
}: {
  jobs: AltTextJobSummary[];
  onOpen: (id: string) => void;
  onRefresh: () => void;
  onNewJob: () => void;
  onBack: () => void;
  onDelete: (id: string) => void;
}) {
  const [statusFilter, setStatusFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);

  function handleRefresh() {
    setLoading(true);
    onRefresh();
    setTimeout(() => setLoading(false), 600);
  }

  const counts: Record<string, number> = { all: jobs.length };
  jobs.forEach(j => { counts[j.status] = (counts[j.status] ?? 0) + 1; });

  const filtered = jobs.filter(j => {
    if (statusFilter !== 'all' && j.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      if (
        !j.job_id.toLowerCase().includes(q) &&
        !(j.chapter_name ?? '').toLowerCase().includes(q)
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
            <h1>PDF Jobs</h1>
            <div className="sub">Live status, downloads and retries for every Alt Text PDF run · auto-refreshing</div>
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
              { k: 'all',       label: 'All' },
              { k: 'running',   label: 'Running' },
              { k: 'pending',   label: 'Pending' },
              { k: 'completed', label: 'Completed' },
              { k: 'failed',    label: 'Failed' },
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
            <table className="jobs" style={{ minWidth: 700 }}>
              <thead>
                <tr>
                  <th>File / Name</th>
                  <th>Job ID</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Images</th>
                  <th>Created</th>
                  <th style={{ textAlign: 'right', width: 146 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(job => (
                  <tr key={job.job_id} onClick={() => onOpen(job.job_id)} style={{ cursor: 'pointer' }}>
                    <td>
                      <div className="file-cell">
                        <div className="file-icon"><span className="ext">PDF</span></div>
                        <div className="meta">
                          <div className="name" title={job.chapter_name ?? 'Untitled'}>{job.chapter_name ?? 'Untitled'}</div>
                        </div>
                      </div>
                    </td>
                    <td className="jobid" style={{ fontSize: 11 }}>
                      {job.job_id.slice(0, 12)}…
                    </td>
                    <td>
                      <span style={{ fontSize: 12, color: 'var(--muted)' }}>{job.job_type}</span>
                    </td>
                    <td>
                      <span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span>
                    </td>
                    <td>
                      <span style={{ fontSize: 13 }}>{job.images_count != null ? job.images_count : '—'}</span>
                    </td>
                    <td style={{ fontSize: 12, color: 'var(--muted)', whiteSpace: 'nowrap' }}>
                      {formatDate(job.created_at)}
                    </td>
                    <td onClick={e => e.stopPropagation()}>
                      <div className="actions-cell">
                        {job.status === 'completed' && job.job_id && (
                          <a
                            href={altTextApi.downloadExcelUrl(job.job_id)}
                            download
                            className="icon-btn primary"
                            title="Download Excel"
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
// Job Drawer — slide-over detail panel for a single PDF job
// ─────────────────────────────────────────────────────────────────────────────

function PdfJobDrawer({
  job,
  onClose,
  onDelete,
}: {
  job: AltTextJobSummary;
  onClose: () => void;
  onDelete: (id: string) => void;
}) {
  const [detail, setDetail] = useState<AltTextJobDetail | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    altTextApi.getJob(job.job_id)
      .then(d => setDetail(d))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [job.job_id]);

  // Poll if active
  useEffect(() => {
    if (job.status !== 'pending' && job.status !== 'running') return;
    const id = setInterval(async () => {
      try {
        const d = await altTextApi.getJob(job.job_id);
        setDetail(d);
      } catch { /* ignore */ }
    }, 3000);
    return () => clearInterval(id);
  }, [job.job_id, job.status]);

  return (
    <>
      <div className="drawer-mask" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <div className="file-icon"><span className="ext">PDF</span></div>
          <div className="meta-block">
            <h2>{job.chapter_name ?? 'Untitled'}</h2>
            <div className="sub">
              <span className="mono">{job.job_id}</span> · {job.job_type}
            </div>
            <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
              <span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span>
              {job.status === 'completed' && (
                <a href={altTextApi.downloadExcelUrl(job.job_id)} download className="btn btn-primary btn-sm"
                  onClick={e => e.stopPropagation()}>
                  <I.Download /> Download Excel
                </a>
              )}
              {job.images_count != null && (
                <span style={{ fontSize: 12, color: 'var(--muted)' }}>{job.images_count} images</span>
              )}
              <DrawerDeleteBtn jobId={job.job_id} onDelete={onDelete} onClose={onClose} />
            </div>
          </div>
          <button className="close" onClick={onClose}><I.X /></button>
        </div>


        <div className="drawer-body">
          {loading && !detail && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: 20, color: 'var(--muted)' }}>
              <span className="atpdf-spinner" style={{ borderColor: 'var(--border)', borderTopColor: 'var(--accent)' }} /> Loading…
            </div>
          )}

          {detail && (
            <>
              {/* Error */}
              {detail.error && (
                <section>
                  <h4>Error</h4>
                  <div style={{
                    background: 'var(--red-50)', border: '1px solid color-mix(in oklab, var(--red) 20%, var(--border))',
                    borderRadius: 10, padding: '12px 14px', color: 'var(--red)', fontSize: 12.5,
                    fontFamily: "'JetBrains Mono', monospace",
                  }}>{detail.error}</div>
                </section>
              )}

              {/* Downloads */}
              {detail.status === 'completed' && (
                <section>
                  <h4>Downloads</h4>
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                    {detail.excel_filename && (
                      <a href={altTextApi.downloadExcelUrl(detail.job_id)} download className="atpdf-dl-btn atpdf-dl-excel">
                        <I.Download /> Download Excel
                      </a>
                    )}
                    {detail.zip_filename && (
                      <a href={altTextApi.downloadZipUrl(detail.job_id)} download className="atpdf-dl-btn atpdf-dl-zip">
                        <I.Download /> Download ZIP ({detail.total_pdfs} reports)
                      </a>
                    )}
                    {detail.json_filename && (
                      <a href={altTextApi.downloadJsonUrl(detail.job_id)} download className="atpdf-dl-btn atpdf-dl-json">
                        <I.Download /> Download JSON
                      </a>
                    )}
                  </div>
                </section>
              )}

              {/* Summary */}
              <section>
                <h4>Summary</h4>
                <div className="stat-grid">
                  <div className="stat"><div className="lbl">Status</div><div className="val">{detail.status}</div></div>
                  <div className="stat"><div className="lbl">Type</div><div className="val">{detail.job_type}</div></div>
                  <div className="stat"><div className="lbl">Images</div><div className="val">{detail.images_count ?? '—'}</div></div>
                  <div className="stat"><div className="lbl">Created</div><div className="val" style={{ fontSize: 13 }}>{formatDate(detail.created_at)}</div></div>
                </div>
              </section>

              {/* Logs */}
              {detail.logs.length > 0 && (
                <section>
                  <h4>Activity log</h4>
                  <div className="log-stream">
                    {detail.logs.map((line, i) => (
                      <div key={i}>{line}</div>
                    ))}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}

// ─────────────────────────────────────────────────────────────────────────────
// Settings — matches ICC Settings pattern (settings-grid)
// ─────────────────────────────────────────────────────────────────────────────

function PdfSettings({
  onToast,
  onBack,
}: {
  onToast: (msg: string, kind?: string) => void;
  onBack: () => void;
}) {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState<AppConfig | null>(null);

  useEffect(() => {
    altTextApi.getConfig()
      .then(c => { setDraft(c); })
      .catch(() => onToast('Could not load config — is the service running?', 'error'))
      .finally(() => setLoading(false));
  }, [onToast]);

  async function save() {
    if (!draft) return;
    setSaving(true);
    try {
      await Promise.all([
        altTextApi.updateModelConfig(draft.model),
        altTextApi.updateLengthConfig(draft.length),
        altTextApi.updateProcessingConfig(draft.processing),
      ]);
      onToast('Config saved.', 'success');
    } catch {
      onToast('Failed to save config.', 'error');
    } finally {
      setSaving(false);
    }
  }

  function patch<K extends keyof AppConfig>(section: K, updates: Partial<AppConfig[K]>) {
    setDraft(prev => prev ? { ...prev, [section]: { ...prev[section], ...updates } } : prev);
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
        <div className="atpdf-config-loading">Service unavailable — start the pdf-alt-text container first.</div>
      </div>
    );
  }

  const modelIds = [draft.model.generation_model, draft.model.review_model, draft.model.translation_model];

  return (
    <div className="settings-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Settings /></div>
          <div>
            <h1>Settings</h1>
            <div className="sub">Models, length limits and S3 defaults for the Alt Text PDF pipeline.</div>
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
          <a href="#processing">Processing</a>
        </aside>

        <div className="settings-content">
          <section id="model" className="config-panel">
            <div className="section-title">Model</div>
            <div className="row">
              <div>
                <label>Generation model</label>
                <div className="desc">Used to generate the initial short + long alt text per image.</div>
              </div>
              <select value={draft.model.generation_model} onChange={e => patch('model', { generation_model: e.target.value })}>
                {ALT_TEXT_MODELS.map(m => <option key={m.id} value={m.id}>{formatModelOption(m)}</option>)}
                {!ALT_TEXT_MODELS.some(m => m.id === draft.model.generation_model) && (
                  <option value={draft.model.generation_model}>Custom: {draft.model.generation_model}</option>
                )}
              </select>
            </div>
            <div className="row">
              <div>
                <label>Review model</label>
                <div className="desc">Refines the generated text against the brief and length limits.</div>
              </div>
              <select value={draft.model.review_model} onChange={e => patch('model', { review_model: e.target.value })}>
                {ALT_TEXT_MODELS.map(m => <option key={m.id} value={m.id}>{formatModelOption(m)}</option>)}
                {!ALT_TEXT_MODELS.some(m => m.id === draft.model.review_model) && (
                  <option value={draft.model.review_model}>Custom: {draft.model.review_model}</option>
                )}
              </select>
            </div>
            <div className="row">
              <div>
                <label>Translation model</label>
                <div className="desc">Used only in bilingual mode (Italian ↔ English).</div>
              </div>
              <select value={draft.model.translation_model} onChange={e => patch('model', { translation_model: e.target.value })}>
                {ALT_TEXT_MODELS.map(m => <option key={m.id} value={m.id}>{formatModelOption(m)}</option>)}
                {!ALT_TEXT_MODELS.some(m => m.id === draft.model.translation_model) && (
                  <option value={draft.model.translation_model}>Custom: {draft.model.translation_model}</option>
                )}
              </select>
            </div>
            <div className="row">
              <div>
                <label>Max retries</label>
                <div className="desc">Per-image retries on transient model errors.</div>
              </div>
              <input type="number" min={1} max={20} value={draft.model.max_retries}
                onChange={e => patch('model', { max_retries: Number(e.target.value) })} />
            </div>
            <div className="row">
              <div>
                <label>Initial backoff (s)</label>
                <div className="desc">Starting delay for exponential retries.</div>
              </div>
              <input type="number" min={0.5} max={30} step={0.5} value={draft.model.initial_backoff}
                onChange={e => patch('model', { initial_backoff: Number(e.target.value) })} />
            </div>
            <div className="row" style={{ borderBottom: 'none' }}>
              <div style={{ flex: 1 }}>
                <CostHint modelIds={modelIds} />
              </div>
            </div>
          </section>

          <section id="length" className="config-panel">
            <div className="section-title">Length constraints</div>
            <div className="row">
              <div><label>Short min words</label></div>
              <input type="number" min={1} value={draft.length.short_min_words}
                onChange={e => patch('length', { short_min_words: Number(e.target.value) })} />
            </div>
            <div className="row">
              <div><label>Short max words</label></div>
              <input type="number" min={1} value={draft.length.short_max_words}
                onChange={e => patch('length', { short_max_words: Number(e.target.value) })} />
            </div>
            <div className="row">
              <div>
                <label>Short min chars (bilingual)</label>
                <div className="desc">Lower bound for the bilingual short alt text.</div>
              </div>
              <input type="number" min={1} value={draft.length.short_min_chars}
                onChange={e => patch('length', { short_min_chars: Number(e.target.value) })} />
            </div>
            <div className="row">
              <div>
                <label>Short max chars (bilingual)</label>
                <div className="desc">Upper bound for the bilingual short alt text.</div>
              </div>
              <input type="number" min={1} value={draft.length.short_max_chars}
                onChange={e => patch('length', { short_max_chars: Number(e.target.value) })} />
            </div>
          </section>

          <section id="processing" className="config-panel">
            <div className="section-title">Processing</div>
            <div className="row">
              <div>
                <label>Output language</label>
                <div className="desc">Default language for new jobs (can be overridden per upload).</div>
              </div>
              <select
                value={draft.processing.output_language}
                onChange={e => patch('processing', { output_language: e.target.value as 'english' | 'italian' })}
              >
                <option value="english">English</option>
                <option value="italian">Italian</option>
              </select>
            </div>
            <div className="row">
              <div>
                <label>Alt workers</label>
                <div className="desc">Parallel image-captioning workers per job.</div>
              </div>
              <input type="number" min={1} max={64} value={draft.processing.alt_workers}
                onChange={e => patch('processing', { alt_workers: Number(e.target.value) })} />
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

