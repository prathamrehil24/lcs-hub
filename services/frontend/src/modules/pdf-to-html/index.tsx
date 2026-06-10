/**
 * PDF → HTML Module
 *
 * Simple PDF-to-HTML conversion: Upload PDF → Extract → Auto-generate HTML ZIP → S3 + Jobs
 */
import { useState, useEffect, useRef, useCallback } from 'react';
import { pdfToEpubApi, type UploadResponse, type ProcessingStatus, type TrackedJob } from '../../services/pdfToEpubApi';
import { I } from '../../components/icons';
import { ToolLanding } from '../../components/ToolLanding';

export type PdfToHtmlRoute = 'landing' | 'upload' | 'list' | 'activity' | 'settings';

interface PdfToHtmlModuleProps {
  route: PdfToHtmlRoute;
  onRouteChange: (r: PdfToHtmlRoute) => void;
  onToast: (msg: string, kind?: string) => void;
}

/* ── localStorage helpers ─────────────────────────────────────────────────── */
interface StoredJob {
  job_id: string;
  filename: string;
  status: string;
  job_type: string;
  created_at: string;
  s3_url: string | null;
  output_filename: string | null;
  error?: string | null;
}

const STORAGE_KEY = 'pdf2html_jobs';
function loadStoredJobs(): StoredJob[] {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]'); } catch { return []; }
}
function saveStoredJobs(jobs: StoredJob[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Module root                                                              */
/* ═══════════════════════════════════════════════════════════════════════════ */

export function PdfToHtmlModule({ route, onRouteChange, onToast }: PdfToHtmlModuleProps) {
  const [jobs, setJobs] = useState<StoredJob[]>(loadStoredJobs);
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => { saveStoredJobs(jobs); }, [jobs]);

  const refreshJobs = useCallback(async () => {
    try {
      const remote = await pdfToEpubApi.listJobs();
      setJobs(prev => {
        const merged = [...prev];
        for (const rj of remote) {
          if (rj.job_type !== 'pdf_to_html') continue;
          const idx = merged.findIndex(j => j.job_id === rj.job_id);
          if (idx >= 0) {
            merged[idx] = {
              ...merged[idx],
              status: rj.status,
              s3_url: rj.s3_url,
              output_filename: rj.output_filename,
              error: rj.error
            };
          } else {
            merged.push({
              job_id: rj.job_id,
              filename: rj.filename,
              status: rj.status,
              job_type: rj.job_type,
              created_at: rj.created_at,
              s3_url: rj.s3_url,
              output_filename: rj.output_filename,
              error: rj.error
            });
          }
        }
        return merged.sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
      });
    } catch { /* silent */ }
  }, []);

  useEffect(() => { refreshJobs(); }, [refreshJobs]);

  // Poll active jobs
  useEffect(() => {
    const hasActive = jobs.some(j => j.status === 'processing');
    if (!hasActive) return;
    const id = setInterval(refreshJobs, 4000);
    return () => clearInterval(id);
  }, [jobs, refreshJobs]);

  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpenId(null); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, []);

  function handleConversionComplete(job: StoredJob) {
    setJobs(prev => {
      const idx = prev.findIndex(j => j.job_id === job.job_id);
      if (idx >= 0) { const u = [...prev]; u[idx] = job; return u; }
      return [job, ...prev];
    });
    onToast('Conversion job started!', 'success');
    onRouteChange('list');
  }

  const handleDelete = useCallback(async (id: string) => {
    try {
      await pdfToEpubApi.deleteJob(id);
      setJobs(prev => prev.filter(j => j.job_id !== id));
      if (openId === id) setOpenId(null);
      onToast('Job deleted', 'success');
    } catch {
      onToast('Delete failed', 'error');
    }
  }, [openId, setJobs, onToast]);

  const handleStop = useCallback(async (id: string) => {
    try {
      await pdfToEpubApi.cancel(id);
      onToast('Job stopped', 'success');
      setTimeout(() => refreshJobs(), 800);
    } catch {
      onToast('Stop failed', 'error');
    }
  }, [refreshJobs, onToast]);

  function handleOpenJob(id: string) {
    setOpenId(id);
    if (route !== 'list') onRouteChange('list');
  }

  const openJob = openId ? jobs.find(j => j.job_id === openId) ?? null : null;
  const htmlJobs = jobs.filter(j => j.job_type === 'pdf_to_html');

  return (
    <>
      {route === 'landing' && (
        <ToolLanding
          title="PDF → HTML"
          subtitle="Convert PDF documents to structured HTML with embedded images. Output is a downloadable ZIP uploaded to S3."
          onStart={() => onRouteChange('upload')}
          onJobs={() => onRouteChange('list')}
          onActivity={() => onRouteChange('list')}
          onSettings={() => onRouteChange('settings')}
          startLabel="Convert a PDF"
          startDesc="Upload a PDF — it will be automatically converted to a clean HTML document with images, packaged as a ZIP."
          startBadges={['PDF', 'HTML', 'ZIP']}
          jobsLabel="View all jobs"
          jobsDesc="Track running conversions, download HTML ZIPs, view S3 links."
          jobCount={htmlJobs.length}
          activityDesc="See conversion progress and status for all PDF → HTML jobs."
          settingsDesc="Configure output preferences for HTML generation."
          infoItems={[
            { icon: <I.Check />,    text: 'Clean semantic HTML output' },
            { icon: <I.Zap />,      text: 'Images extracted & bundled in ZIP' },
            { icon: <I.Activity />, text: 'Automatic S3 upload on completion' },
          ]}
        />
      )}
      {route === 'upload' && (
        <HtmlUpload
          onComplete={handleConversionComplete}
          onError={msg => onToast(msg, 'error')}
          onBack={() => onRouteChange('landing')}
          setJobs={setJobs}
        />
      )}
      {(route === 'list' || route === 'activity') && (
        <HtmlJobsList
          jobs={htmlJobs}
          onOpen={handleOpenJob}
          onRefresh={refreshJobs}
          onNewJob={() => onRouteChange('upload')}
          onBack={() => onRouteChange('landing')}
          onDelete={handleDelete}
          onStop={handleStop}
        />
      )}
      {route === 'settings' && (
        <HtmlConvertSettings onBack={() => onRouteChange('landing')} />
      )}
      {openJob && <HtmlJobDrawer job={openJob} onClose={() => setOpenId(null)} onDelete={handleDelete} onStop={handleStop} />}
    </>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Upload + auto-convert                                                    */
/* ═══════════════════════════════════════════════════════════════════════════ */

function HtmlUpload({
  onComplete, onError, onBack, setJobs,
}: {
  onComplete: (job: StoredJob) => void;
  onError: (msg: string) => void;
  onBack: () => void;
  setJobs: React.Dispatch<React.SetStateAction<StoredJob[]>>;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'extracting' | 'generating'>('idle');
  const [progress, setProgress] = useState<{ pct: number; msg: string } | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const pollingRef = useRef<ReturnType<typeof setInterval> | null>(null);

  function pickFile(f: File) {
    const ext = f.name.split('.').pop()?.toLowerCase();
    if (ext !== 'pdf') { setFileError('Only .pdf files are accepted.'); setFile(null); return; }
    setFileError(null);
    setFile(f);
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault(); setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) pickFile(f);
  }

  useEffect(() => {
    return () => { if (pollingRef.current) clearInterval(pollingRef.current); };
  }, []);

  async function submit() {
    if (!file || uploading) return;
    setUploading(true);
    setPhase('uploading');
    setProgress({ pct: 0, msg: 'Uploading PDF…' });

    try {
      // 1. Upload the PDF
      const res: UploadResponse = await pdfToEpubApi.uploadPdf(file, { jobType: 'pdf_to_html' });

      // Add to stored jobs
      const newJob: StoredJob = {
        job_id: res.session_id,
        filename: file.name,
        status: 'processing',
        job_type: 'pdf_to_html',
        created_at: new Date().toISOString(),
        s3_url: null,
        output_filename: null,
      };
      setJobs(prev => [newJob, ...prev]);

      onComplete(newJob);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { error?: string } } })?.response?.data?.error ?? 'Upload failed.';
      onError(msg);
    } finally {
      setUploading(false);
      setPhase('idle');
      setProgress(null);
    }
  }

  function formatSize(bytes: number) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  const phaseLabels = {
    idle: '',
    uploading: 'Step 1/3 · Uploading',
    extracting: 'Step 2/3 · Extracting',
    generating: 'Step 3/3 · Generating HTML',
  };

  return (
    <div className="upload-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Code /></div>
          <div>
            <h1>Convert PDF to HTML</h1>
            <div className="sub">Upload a PDF — it will be processed, converted to HTML with images, and packaged as a ZIP for download.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Cancel</button>
        </div>
      </div>

      {/* Progress overlay */}
      {uploading && progress && (
        <div className="atpdf-pipeline-steps" style={{ marginBottom: 20, padding: '20px 24px', background: 'var(--surface-2)', borderRadius: 12, border: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }}>
            <span className="atpdf-spinner" style={{ borderColor: 'var(--border)', borderTopColor: 'var(--accent)' }} />
            <div>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{phaseLabels[phase]}</div>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 2 }}>{progress.msg}</div>
            </div>
          </div>
          <div style={{ height: 6, borderRadius: 3, background: 'var(--border)', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${progress.pct}%`, background: 'var(--accent)', borderRadius: 3, transition: 'width .4s ease' }} />
          </div>
          <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 6, textAlign: 'right' }}>{Math.round(progress.pct)}%</div>
        </div>
      )}

      {/* Dropzone */}
      {!uploading && (
        <>
          <div
            className={`dropzone ${dragging ? 'dragging' : ''}`}
            onDragOver={e => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
            onClick={() => inputRef.current?.click()}
            style={{ cursor: 'pointer' }}
          >
            <input ref={inputRef} type="file" accept=".pdf,application/pdf" style={{ display: 'none' }}
              onChange={e => { if (e.target.files?.[0]) pickFile(e.target.files[0]); e.target.value = ''; }} />
            <div className="dz-icon"><I.Upload /></div>
            {!file ? (
              <>
                <h3>Drop a PDF file here, or click to browse</h3>
                <p>Single PDF document · up to 500 MB</p>
                {fileError && <p style={{ color: 'var(--red)', fontWeight: 600, marginTop: 8 }}>{fileError}</p>}
                <div className="formats"><span className="fmt-pill">PDF</span> <span className="fmt-pill" style={{ opacity: 0.6 }}>→ HTML</span></div>
              </>
            ) : (
              <>
                <h3 style={{ color: 'var(--accent-600)' }}>{file.name}</h3>
                <p>{formatSize(file.size)} · PDF · ready to convert</p>
                <button className="btn btn-ghost btn-sm" onClick={e => { e.stopPropagation(); setFile(null); }} style={{ marginTop: 8 }}>
                  Choose different file
                </button>
              </>
            )}
          </div>

          {/* Pipeline steps */}
          <div className="atpdf-pipeline-steps" style={{ marginTop: 16 }}>
            <div className="atpdf-step"><span className="atpdf-step-num">1</span> Upload PDF</div>
            <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
            <div className="atpdf-step"><span className="atpdf-step-num">2</span> Extract content</div>
            <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
            <div className="atpdf-step"><span className="atpdf-step-num">3</span> Generate HTML ZIP + S3</div>
          </div>

          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 20 }}>
            <button className="btn btn-secondary" onClick={onBack}>Back</button>
            <button className="btn btn-primary btn-lg" onClick={submit} disabled={!file} style={{ opacity: file ? 1 : 0.5 }}>
              <I.PlaySm /> Upload &amp; Convert
            </button>
          </div>
        </>
      )}
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Jobs list                                                                */
/* ═══════════════════════════════════════════════════════════════════════════ */

function HtmlJobsList({
  jobs, onOpen, onRefresh, onNewJob, onBack, onDelete, onStop,
}: {
  jobs: StoredJob[];
  onOpen: (id: string) => void;
  onRefresh: () => Promise<void>;
  onNewJob: () => void;
  onBack: () => void;
  onDelete: (id: string) => void;
  onStop: (id: string) => void;
}) {
  const [statusFilter, setStatusFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(false);

  function handleRefresh() { setLoading(true); onRefresh().finally(() => setLoading(false)); }

  const counts: Record<string, number> = { all: jobs.length };
  jobs.forEach(j => { counts[j.status] = (counts[j.status] ?? 0) + 1; });

  const filtered = jobs.filter(j => {
    if (statusFilter !== 'all' && j.status !== statusFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      if (!j.job_id.toLowerCase().includes(q) && !j.filename.toLowerCase().includes(q)) return false;
    }
    return true;
  });

  return (
    <div>
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.List /></div>
          <div>
            <h1>HTML Conversion Jobs</h1>
            <div className="sub">Track PDF → HTML conversions, download HTML ZIPs, view S3 links</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onBack}>Back to home</button>
          <button className="btn btn-primary" onClick={onNewJob}><I.Plus /> New conversion</button>
        </div>
      </div>

      <div className="jobs-bar">
        <div className="jobs-filters">
          <div className="filter-chips">
            {[
              { k: 'all', label: 'All' },
              { k: 'processing', label: 'Processing' },
              { k: 'completed', label: 'Completed' },
              { k: 'error', label: 'Error' },
            ].map(opt => (
              <button key={opt.k} className={`chip ${statusFilter === opt.k ? 'active' : ''}`} onClick={() => setStatusFilter(opt.k)}>
                {opt.label}<span className="count">{counts[opt.k] ?? 0}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="search-box">
          <I.Search />
          <input type="text" placeholder="Search file name or job ID" value={search} onChange={e => setSearch(e.target.value)} />
          {search && <button className="copy-btn" onClick={() => setSearch('')}><I.X /></button>}
        </div>
      </div>

      <div className="table-card">
        {filtered.length === 0 ? (
          <div className="empty-state">
            <div className="es-icon"><I.Inbox /></div>
            <h3>No jobs match this filter</h3>
            <p>Try a different status or search term, or start a new conversion.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="jobs" style={{ minWidth: 600 }}>
              <thead>
                <tr>
                  <th>File</th>
                  <th>Job ID</th>
                  <th>Status</th>
                  <th>S3</th>
                  <th>Created</th>
                  <th style={{ textAlign: 'right', width: 146 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map(job => (
                  <tr key={job.job_id} onClick={() => onOpen(job.job_id)} style={{ cursor: 'pointer' }}>
                    <td>
                      <div className="file-cell">
                        <div className="file-icon"><span className="ext">HTML</span></div>
                        <div className="meta"><div className="name" title={job.filename}>{job.filename}</div></div>
                      </div>
                    </td>
                    <td className="jobid" style={{ fontSize: 11 }}>{job.job_id.slice(0, 12)}…</td>
                    <td><span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span></td>
                    <td>
                      {job.s3_url ? (
                        <a href={job.s3_url} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()}
                          style={{ fontSize: 11, color: 'var(--accent)' }}>View ↗</a>
                      ) : <span style={{ fontSize: 11, color: 'var(--muted)' }}>—</span>}
                    </td>
                    <td style={{ fontSize: 12, color: 'var(--muted)', whiteSpace: 'nowrap' }}>{fmtDate(job.created_at)}</td>
                    <td onClick={e => e.stopPropagation()}>
                      <div className="actions-cell">
                        {job.status === 'completed' && job.output_filename && (
                          <a href={pdfToEpubApi.downloadUrl(job.output_filename)} download className="icon-btn primary" title="Download HTML ZIP"
                            onClick={e => e.stopPropagation()}><I.Download /></a>
                        )}
                        {job.status === 'processing' && (
                          <button className="icon-btn danger" title="Stop job" onClick={() => onStop(job.job_id)}><I.Stop /></button>
                        )}
                        <DeleteBtn jobId={job.job_id} onDelete={onDelete} />
                        <button className="icon-btn" title="View details" onClick={() => onOpen(job.job_id)}><I.Eye /></button>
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
        Showing <strong>{filtered.length}</strong> of {jobs.length} job{jobs.length === 1 ? '' : 's'}
        <button className="atpdf-icon-btn" onClick={handleRefresh} title="Refresh" disabled={loading} style={{ marginLeft: 'auto' }}>
          <I.Retry width={14} height={14} className={loading ? 'spinning' : ''} />
        </button>
      </div>
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Job Drawer                                                               */
/* ═══════════════════════════════════════════════════════════════════════════ */

function HtmlJobDrawer({ job, onClose, onDelete, onStop }: { job: StoredJob; onClose: () => void; onDelete: (id: string) => void; onStop: (id: string) => void }) {
  return (
    <>
      <div className="drawer-mask" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <div className="file-icon"><span className="ext">HTML</span></div>
          <div className="meta-block">
            <h2>{job.filename}</h2>
            <div className="sub"><span className="mono">{job.job_id}</span> · pdf_to_html</div>
            <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
              <span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span>
              {job.status === 'completed' && job.output_filename && (
                <a href={pdfToEpubApi.downloadUrl(job.output_filename)} download className="btn btn-primary btn-sm"
                  onClick={e => e.stopPropagation()}>
                  <I.Download /> Download HTML ZIP
                </a>
              )}
              {job.status === 'processing' && (
                <button className="btn btn-secondary btn-sm" style={{ color: 'var(--red)' }} onClick={() => { onStop(job.job_id); onClose(); }}>
                  <I.Stop /> Stop
                </button>
              )}
              <span style={{ fontSize: 12, color: 'var(--muted)' }}>Created {fmtDate(job.created_at)}</span>
              <DrawerDeleteBtn jobId={job.job_id} onDelete={onDelete} onClose={onClose} />
            </div>
          </div>
          <button className="close" onClick={onClose}><I.X /></button>
        </div>


        <div className="drawer-body">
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
          {job.status === 'completed' && (
            <section>
              <h4>Downloads</h4>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {(job.s3_url || job.output_filename) && (
                  <a href={job.s3_url || pdfToEpubApi.downloadUrl(job.output_filename!)} download className="atpdf-dl-btn atpdf-dl-excel"
                    onClick={e => e.stopPropagation()}>
                    <I.Download /> Download HTML ZIP
                  </a>
                )}
                {job.s3_url && (
                  <a href={job.s3_url} target="_blank" rel="noopener noreferrer" className="atpdf-dl-btn atpdf-dl-json"
                    onClick={e => e.stopPropagation()}>
                    <I.Link /> Open S3 Link
                  </a>
                )}
              </div>
            </section>
          )}
          <section>
            <h4>Summary</h4>
            <div className="stat-grid">
              <div className="stat"><div className="lbl">Status</div><div className="val">{job.status}</div></div>
              <div className="stat"><div className="lbl">File</div><div className="val" style={{ fontSize: 13 }}>{job.filename}</div></div>
              <div className="stat"><div className="lbl">Created</div><div className="val" style={{ fontSize: 13 }}>{fmtDate(job.created_at)}</div></div>
              {job.s3_url && <div className="stat"><div className="lbl">S3</div><div className="val" style={{ fontSize: 11, wordBreak: 'break-all' }}>{job.s3_url}</div></div>}
            </div>
          </section>
          {job.status === 'processing' && (
            <section>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '16px 0', color: 'var(--muted)' }}>
                <span className="atpdf-spinner" style={{ borderColor: 'var(--border)', borderTopColor: 'var(--accent)' }} />
                Converting PDF to HTML — this may take a few minutes…
              </div>
            </section>
          )}
        </div>
      </div>
    </>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Settings                                                                 */
/* ═══════════════════════════════════════════════════════════════════════════ */

function HtmlConvertSettings({ onBack }: { onBack: () => void }) {
  return (
    <div className="settings-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Settings /></div>
          <div>
            <h1>Settings</h1>
            <div className="sub">Default settings for PDF → HTML conversions.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Back</button>
        </div>
      </div>
      <div className="settings-grid">
        <aside className="settings-nav">
          <a href="#defaults" className="active">Defaults</a>
        </aside>
        <div className="settings-content">
          <section id="defaults" className="config-panel">
            <div className="section-title">Conversion Defaults</div>
            <div className="row">
              <div>
                <label>Output Format</label>
                <div className="desc">HTML output is packaged as a ZIP file containing the HTML document and extracted images.</div>
              </div>
              <span style={{ fontSize: 13, color: 'var(--muted)' }}>ZIP (HTML + images)</span>
            </div>
            <div className="row">
              <div>
                <label>S3 Upload</label>
                <div className="desc">Generated HTML ZIPs are automatically uploaded to S3 when AWS credentials are configured.</div>
              </div>
              <span style={{ fontSize: 13, color: 'var(--muted)' }}>Environment-based</span>
            </div>
            <div className="row" style={{ borderBottom: 'none' }}>
              <div>
                <label>Auto-convert</label>
                <div className="desc">PDFs are automatically converted to HTML after extraction completes, without requiring manual section editing.</div>
              </div>
              <span style={{ fontSize: 13, color: 'var(--muted)' }}>Enabled</span>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

/* ── Helpers ─────────────────────────────────────────────────────────────── */

function fmtDate(iso: string) {
  return new Date(iso).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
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

