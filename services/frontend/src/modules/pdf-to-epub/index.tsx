/**
 * PDF → EPUB Module
 *
 * Full PDF-to-EPUB conversion pipeline with section editor.
 * Flow: Upload PDF → Extract & preview → Edit sections + metadata → Generate EPUB → S3 + Jobs
 */
import { useState, useEffect, useRef, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { pdfToEpubApi, type UploadResponse, type ProcessingStatus, type SuggestedSection, type SectionContent } from '../../services/pdfToEpubApi';
import { I } from '../../components/icons';
import { ToolLanding } from '../../components/ToolLanding';

export type PdfToEpubRoute = 'landing' | 'upload' | 'editor' | 'list' | 'activity' | 'settings';

interface PdfToEpubModuleProps {
  route: PdfToEpubRoute;
  onRouteChange: (r: PdfToEpubRoute) => void;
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

const STORAGE_KEY = 'pdf2epub_jobs';
function loadStoredJobs(): StoredJob[] {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]'); } catch { return []; }
}
function saveStoredJobs(jobs: StoredJob[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(jobs));
}

/* ── Session state persisted across route changes ────────────────────────── */
interface SessionState {
  sessionId: string;
  filename: string;
  title: string;
  language: string;
  sections: EditorSection[];
  extractedContent: SectionContent[];
}

interface EditorSection {
  id: string;
  title: string;
  type: 'frontmatter' | 'bodymatter' | 'backmatter';
  startPage: number;
  endPage: number;
  content?: string | null;
  fullXhtml?: string | null;
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Module root                                                              */
/* ═══════════════════════════════════════════════════════════════════════════ */

export function PdfToEpubModule({ route, onRouteChange, onToast }: PdfToEpubModuleProps) {
  const [jobs, setJobs] = useState<StoredJob[]>(loadStoredJobs);
  const [openId, setOpenId] = useState<string | null>(null);
  const [sessionState, setSessionState] = useState<SessionState | null>(null);

  useEffect(() => { saveStoredJobs(jobs); }, [jobs]);

  const refreshJobs = useCallback(async () => {
    try {
      const remote = await pdfToEpubApi.listJobs();
      setJobs(prev => {
        const merged = [...prev];
        for (const rj of remote) {
          const idx = merged.findIndex(j => j.job_id === rj.job_id);
          if (idx >= 0) {
            merged[idx] = { ...merged[idx], status: rj.status, s3_url: rj.s3_url, output_filename: rj.output_filename, error: rj.error };
          }
        }
        return merged;
      });
    } catch { /* silent */ }
  }, []);

  useEffect(() => { refreshJobs(); }, [refreshJobs]);

  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpenId(null); };
    window.addEventListener('keydown', h);
    return () => window.removeEventListener('keydown', h);
  }, []);

  function handleExtractionComplete(sess: SessionState) {
    setSessionState(sess);
    onRouteChange('editor');
  }

  function handleEpubGenerated(job: StoredJob) {
    setJobs(prev => {
      const idx = prev.findIndex(j => j.job_id === job.job_id);
      if (idx >= 0) { const u = [...prev]; u[idx] = job; return u; }
      return [job, ...prev];
    });
    onToast('EPUB generated successfully!', 'success');
    onRouteChange('list');
    setSessionState(null);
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
  const epubJobs = jobs.filter(j => j.job_type === 'pdf_to_epub');

  return (
    <>
      {route === 'landing' && (
        <ToolLanding
          title="PDF → EPUB"
          subtitle="Convert any PDF into a fully structured, accessible EPUB with section editing, metadata control and S3 storage."
          onStart={() => onRouteChange('upload')}
          onJobs={() => onRouteChange('list')}
          onActivity={() => onRouteChange('list')}
          onSettings={() => onRouteChange('settings')}
          startLabel="Convert a PDF"
          startDesc="Upload a PDF document. Pages are extracted, sections are intelligently detected, and you can edit everything before generating the EPUB."
          startBadges={['PDF', 'Section Editor', 'Metadata']}
          jobsLabel="View all jobs"
          jobsDesc="Track running conversions, download generated EPUBs, view S3 links."
          jobCount={epubJobs.length}
          activityDesc="See conversion progress and live status across every PDF → EPUB job."
          settingsDesc="Configure default language, AI mode, and conversion preferences."
          infoItems={[
            { icon: <I.Check />,    text: 'Intelligent section detection via AI' },
            { icon: <I.Zap />,      text: 'Full metadata editor (title, author, ISBN)' },
            { icon: <I.Activity />, text: 'S3 upload and accessible EPUB output' },
          ]}
        />
      )}
      {route === 'upload' && (
        <EpubUpload
          onExtractionComplete={handleExtractionComplete}
          onError={msg => onToast(msg, 'error')}
          onBack={() => onRouteChange('landing')}
          setJobs={setJobs}
        />
      )}
      {route === 'editor' && sessionState && (
        <EpubEditor
          session={sessionState}
          onGenerated={handleEpubGenerated}
          onBack={() => onRouteChange('upload')}
        />
      )}
      {(route === 'list' || route === 'activity') && (
        <EpubJobsList
          jobs={epubJobs}
          onOpen={handleOpenJob}
          onRefresh={refreshJobs}
          onNewJob={() => onRouteChange('upload')}
          onBack={() => onRouteChange('landing')}
          onDelete={handleDelete}
          onStop={handleStop}
        />
      )}
      {route === 'settings' && (
        <EpubConvertSettings onBack={() => onRouteChange('landing')} />
      )}
      {openJob && <EpubJobDrawer job={openJob} onClose={() => setOpenId(null)} onDelete={handleDelete} onStop={handleStop} />}
    </>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Upload + extraction                                                      */
/* ═══════════════════════════════════════════════════════════════════════════ */

function EpubUpload({
  onExtractionComplete, onError, onBack, setJobs,
}: {
  onExtractionComplete: (s: SessionState) => void;
  onError: (msg: string) => void;
  onBack: () => void;
  setJobs: React.Dispatch<React.SetStateAction<StoredJob[]>>;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [fileError, setFileError] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ stage: string; pct: number; msg: string } | null>(null);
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

  // Cleanup polling on unmount
  useEffect(() => {
    return () => { if (pollingRef.current) clearInterval(pollingRef.current); };
  }, []);

  async function submit() {
    if (!file || uploading) return;
    setUploading(true);
    setProgress({ stage: 'uploading', pct: 0, msg: 'Uploading PDF…' });

    try {
      const res: UploadResponse = await pdfToEpubApi.uploadPdf(file);

      // Add to stored jobs
      const newJob: StoredJob = {
        job_id: res.session_id,
        filename: file.name,
        status: 'processing',
        job_type: 'pdf_to_epub',
        created_at: new Date().toISOString(),
        s3_url: null,
        output_filename: null,
      };
      setJobs(prev => [newJob, ...prev]);

      // Start polling for status
      let consecutiveFailures = 0;
      pollingRef.current = setInterval(async () => {
        try {
          const status: ProcessingStatus = await pdfToEpubApi.getStatus(res.session_id);
          consecutiveFailures = 0; // reset on success

          if (status.status === 'processing' && status.progress) {
            setProgress({
              stage: status.progress.stage,
              pct: status.progress.percentage,
              msg: status.progress.message,
            });
          } else if (status.status === 'complete') {
            if (pollingRef.current) clearInterval(pollingRef.current);
            setProgress(null);
            setUploading(false);

            // Build sections from suggested_sections
            const sugSections = status.suggested_sections ?? [];
            const editorSections: EditorSection[] = sugSections.map((s: SuggestedSection, i: number) => ({
              id: String(i + 1),
              title: s.title,
              type: s.type,
              startPage: s.startPage,
              endPage: s.endPage,
            }));

            onExtractionComplete({
              sessionId: res.session_id,
              filename: status.filename ?? file.name,
              title: status.title ?? file.name.replace(/\.pdf$/i, ''),
              language: status.detected_language ?? status.language ?? 'en',
              sections: editorSections,
              extractedContent: status.structure ?? status.extracted_content ?? [],
            });
          } else if (status.status === 'error') {
            if (pollingRef.current) clearInterval(pollingRef.current);
            setUploading(false);
            setProgress(null);
            onError(status.error ?? 'Processing failed');
          }
        } catch (err) {
          consecutiveFailures++;
          console.warn(`Polling error (attempt ${consecutiveFailures}):`, err);
          if (consecutiveFailures >= 15) {
            if (pollingRef.current) clearInterval(pollingRef.current);
            setUploading(false);
            setProgress(null);
            onError('Connection lost or processing failed on server.');
          }
        }
      }, 2000);

    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { error?: string } } })?.response?.data?.error ?? 'Upload failed.';
      onError(msg);
      setUploading(false);
      setProgress(null);
    }
  }

  function formatSize(bytes: number) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  return (
    <div className="upload-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.BookArrow /></div>
          <div>
            <h1>Convert PDF to EPUB</h1>
            <div className="sub">Upload a PDF document — pages will be extracted and you'll be able to edit sections before generating the EPUB.</div>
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
              <div style={{ fontWeight: 600, fontSize: 14 }}>Processing PDF…</div>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 2 }}>{progress.msg}</div>
            </div>
          </div>
          <div style={{ height: 6, borderRadius: 3, background: 'var(--border)', overflow: 'hidden' }}>
            <div style={{ height: '100%', width: `${progress.pct}%`, background: 'var(--accent)', borderRadius: 3, transition: 'width .4s ease' }} />
          </div>
          <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 6, textAlign: 'right' }}>{progress.pct}% · {progress.stage}</div>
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
                <div className="formats"><span className="fmt-pill">PDF</span></div>
              </>
            ) : (
              <>
                <h3 style={{ color: 'var(--accent-600)' }}>{file.name}</h3>
                <p>{formatSize(file.size)} · PDF · ready to process</p>
                <button className="btn btn-ghost btn-sm" onClick={e => { e.stopPropagation(); setFile(null); }} style={{ marginTop: 8 }}>
                  Choose different file
                </button>
              </>
            )}
          </div>

          {/* Pipeline steps */}
          <div className="atpdf-pipeline-steps" style={{ marginTop: 16 }}>
            <div className="atpdf-step"><span className="atpdf-step-num">1</span> Extract pages &amp; images</div>
            <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
            <div className="atpdf-step"><span className="atpdf-step-num">2</span> AI section detection</div>
            <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
            <div className="atpdf-step"><span className="atpdf-step-num">3</span> Edit sections &amp; metadata</div>
            <div className="atpdf-step-arrow"><I.ArrowRight width={12} height={12} /></div>
            <div className="atpdf-step"><span className="atpdf-step-num">4</span> Generate EPUB + S3</div>
          </div>

          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 20 }}>
            <button className="btn btn-secondary" onClick={onBack}>Back</button>
            <button className="btn btn-primary btn-lg" onClick={submit} disabled={!file} style={{ opacity: file ? 1 : 0.5 }}>
              <I.PlaySm /> Upload &amp; Extract
            </button>
          </div>
        </>
      )}
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Section Editor                                                           */
/* ═══════════════════════════════════════════════════════════════════════════ */

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Dynamic Spacing Styles & Custom CSS                                      */
/* ═══════════════════════════════════════════════════════════════════════════ */

const generateSpacingStyles = () => {
  let css = '';
  // pt-0 to pt-112
  for (let i = 0; i <= 112; i++) {
    css += `  .pt-${i} { margin-top: ${i}pt !important; margin-bottom: 0 !important; }\n`;
  }
  // ti, pl, hang, ml-neg from 0 to 100
  for (let i = 0; i <= 100; i++) {
    const val = (i / 10).toFixed(1);
    css += `  .ti-${i} { text-indent: ${val}em !important; }\n`;
    css += `  .pl-${i} { padding-left: ${val}em !important; }\n`;
    css += `  .hang-${i} { padding-left: ${val}em !important; text-indent: -${val}em !important; }\n`;
    css += `  .ml-neg-${i} { margin-left: -${val}em !important; }\n`;
  }
  return css;
};

const EDITOR_CUSTOM_CSS = `
  /* Custom Scrollbar */
  .workspace-shell ::-webkit-scrollbar {
      width: 10px;
      height: 10px;
  }
  .workspace-shell ::-webkit-scrollbar-track {
      background: #fafafa;
  }
  .workspace-shell ::-webkit-scrollbar-thumb {
      background: #e5e7eb;
      border-radius: 5px;
  }
  .workspace-shell ::-webkit-scrollbar-thumb:hover {
      background: #d1d5db;
  }
  /* Editor Toolbar dropdown */
  .toolbar-dropdown {
      position: absolute;
      top: calc(100% + 4px);
      right: 0;
      background: #fff;
      border: 1px solid #e5e7eb;
      border-radius: 10px;
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
      z-index: 9999;
      min-width: 200px;
      padding: 6px;
      animation: toolbarDropdownIn 0.15s ease;
      max-height: min(70vh, 420px);
      overflow-y: auto;
      overscroll-behavior: contain;
  }
  .toolbar-scroll {
      overflow-x: auto;
      overflow-y: hidden;
      scrollbar-width: thin;
      scrollbar-color: #d6a55a #f5f5f5;
  }
  .toolbar-scroll::-webkit-scrollbar {
      height: 7px;
  }
  .toolbar-scroll::-webkit-scrollbar-thumb {
      background: rgba(216, 150, 53, 0.45);
      border-radius: 999px;
  }
  .workspace-shell,
  .workspace-main,
  .pdf-pane,
  .editor-pane,
  .sidebar-pane {
      min-width: 0;
      min-height: 0;
  }
  .workspace-main {
      flex: 1 1 auto;
  }
  .pdf-pane {
      flex: 1.08 1 0%;
  }
  .editor-pane {
      flex: 0.92 1 0%;
  }
  .app-shell {
      height: 100dvh;
      min-height: 100dvh;
  }
  .compact-progress-shell {
      background: linear-gradient(135deg, rgba(255, 251, 244, 0.96), rgba(247, 247, 246, 0.98));
      border-bottom: 1px solid rgba(216, 150, 53, 0.16);
  }
  .brand-progress-track {
      position: relative;
      width: 100%;
      height: 8px;
      border-radius: 999px;
      overflow: hidden;
      background: linear-gradient(90deg, #f2eadf, #ece7df);
      box-shadow: inset 0 1px 2px rgba(17, 24, 39, 0.08);
  }
  .brand-progress-fill {
      position: relative;
      height: 100%;
      border-radius: 999px;
      background: linear-gradient(90deg, #efaa46 0%, #d89635 52%, #b97820 100%);
      transition: width 0.35s ease;
      overflow: hidden;
  }
  .brand-progress-fill::after {
      content: "";
      position: absolute;
      inset: 0;
      background: linear-gradient(90deg, transparent 0%, rgba(255, 255, 255, 0.2) 30%, rgba(255, 255, 255, 0.65) 50%, rgba(255, 255, 255, 0.2) 70%, transparent 100%);
      transform: translateX(-100%);
      animation: brandProgressScan 1.4s linear infinite;
  }
  .progress-techline {
      letter-spacing: 0.08em;
  }
  @keyframes brandProgressScan {
      to { transform: translateX(100%); }
  }
  @media (max-width: 1180px) {
      .workspace-main {
          flex-direction: column !important;
      }
      .pdf-pane,
      .editor-pane {
          flex: 1 1 50% !important;
          max-width: none !important;
      }
  }
  @media (max-width: 860px) {
      .sidebar-pane {
          width: 18rem !important;
      }
  }
  @keyframes toolbarDropdownIn {
      from { opacity: 0; transform: translateY(-6px); }
      to { opacity: 1; transform: translateY(0); }
  }
  .toolbar-dropdown-group-label {
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: #9ca3af;
      padding: 6px 8px 2px;
  }
  .toolbar-dropdown-separator {
      height: 1px;
      background: #f3f4f6;
      margin: 4px 0;
  }
  /* Editor Styles */
  .editor-content {
      outline: none;
      min-height: 500px;
  }
  /* Hide page-break separators in editor */
  .editor-content hr.page-break,
  .editor-content hr[class*="page"] {
      display: none !important;
  }
  .editor-content h2 {
      font-size: 1.5em;
      font-weight: bold;
      margin-top: 1em;
      margin-bottom: 0.5em;
      color: #d89635;
  }
  .editor-content p {
      margin-bottom: 0;
      line-height: 1.6;
      color: #374151;
  }
  .editor-content b {
      font-weight: bold;
      color: #111827;
  }
  .editor-content i {
      font-style: italic;
  }
  .editor-content sup {
      vertical-align: super;
      font-size: 0.75em;
      line-height: 0;
  }
  .editor-content sub {
      vertical-align: sub;
      font-size: 0.75em;
      line-height: 0;
  }
  /* Precise PDF Spacing Overrides & Theme Overrides */
  .bg-brand-primary { background-color: #efaa46 !important; }
  .bg-brand-primary-lighter { background-color: #fef6eb !important; }
  .bg-brand-primary\\/10 { background-color: rgba(239, 170, 70, 0.1) !important; }
  .bg-brand-primary\\/20 { background-color: rgba(239, 170, 70, 0.2) !important; }
  .text-brand-primary { color: #efaa46 !important; }
  .text-brand-primary-dark { color: #d89635 !important; }
  .border-brand-primary { border-color: #efaa46 !important; }
  .border-brand-primary\\/20 { border-color: rgba(239, 170, 70, 0.2) !important; }
  .border-brand-primary\\/40 { border-color: rgba(239, 170, 70, 0.4) !important; }
  .hover\\:bg-brand-primary-dark:hover { background-color: #d89635 !important; }
  .hover\\:text-brand-primary:hover { color: #d89635 !important; }
  .focus\\:ring-brand-primary\\/50:focus { --tw-ring-color: rgba(239, 170, 70, 0.5) !important; }
  .focus\\:border-brand-primary:focus { border-color: #efaa46 !important; }
  .bg-brand-light-gray { background-color: #f8f9fa !important; }
  .bg-brand-light-gray\\/50 { background-color: rgba(248, 249, 250, 0.5) !important; }
  /* Text alignment classes */
  .text-center { text-align: center !important; }
  .text-right { text-align: right !important; }
  /* Relative font-size classes */
  .fs-xlarge { font-size: 1.6em !important; }
  .fs-large { font-size: 1.25em !important; }
  .fs-small { font-size: 0.88em !important; }
  .fs-xsmall { font-size: 0.75em !important; }
  /* Letter spacing classes */
  .ls-wide { letter-spacing: 0.15em !important; }
  .ls-tight { letter-spacing: -0.02em !important; }
  /* Small caps and allcaps */
  .small-caps, span.small-caps { font-variant: small-caps !important; }
  .allcaps { text-transform: uppercase !important; letter-spacing: 0.05em; }
  /* Drop cap */
  p.dropcap::first-letter {
      float: left;
      font-size: 3em;
      line-height: 0.8;
      margin-right: 0.1em;
      margin-top: 0.05em;
      font-weight: bold;
  }
  /* Font family classes (auto-detected from PDF) */
  .font-serif, span.font-serif { font-family: Georgia, "Times New Roman", serif !important; }
  .font-sans, span.font-sans { font-family: Helvetica, Arial, sans-serif !important; }
  .font-mono, span.font-mono { font-family: "Courier New", Courier, monospace !important; }
  .font-cursive, span.font-cursive { font-family: "Brush Script MT", cursive !important; }
  .font-fantasy, span.font-fantasy { font-family: Copperplate, Papyrus, fantasy !important; }
  /* Font weight classes */
  .fw-100 { font-weight: 100 !important; }
  .fw-200 { font-weight: 200 !important; }
  .fw-300 { font-weight: 300 !important; }
  .fw-500 { font-weight: 500 !important; }
  .fw-600 { font-weight: 600 !important; }
  .fw-900 { font-weight: 900 !important; }
  /* Formula block */
  .formula-block { text-align: center; margin: 0.8em 0; }
  /* Table block */
  .table-block { margin: 0.8em 0; overflow-x: auto; }
  /* Figcaption */
  figcaption { font-size: 0.9em; text-align: center; color: #555; margin-top: 0.4em; }
`;

const combinedStyles = generateSpacingStyles() + EDITOR_CUSTOM_CSS;

const TECH_PROGRESS_LINES = [
  'Booting document pipeline',
  'Normalizing layout graph',
  'Resolving semantic structure',
  'Stabilizing reading order',
  'Aligning extraction buffers',
  'Building EPUB-ready content',
  'Validating output payload'
];

const getUnifiedProgressTitle = (progress: any) => {
  if (!progress) return 'Processing document';
  if (progress.stage === 'error') return 'Processing interrupted';
  if (progress.stage === 'cancelled') return 'Processing cancelled';
  if (progress.stage === 'complete') return 'Processing complete';
  return 'Processing document';
};

const getUnifiedProgressDetail = (progress: any, tick: number) => {
  if (!progress) return '';
  if (progress.stage === 'error') return progress.message || 'The pipeline reported an error.';
  if (progress.stage === 'cancelled') return 'The active run was stopped before completion.';
  if (progress.stage === 'complete') return 'Output package finalized and ready.';
  const indexBase = Math.min(
    TECH_PROGRESS_LINES.length - 1,
    Math.max(0, Math.floor((progress.percentage || 0) / (100 / TECH_PROGRESS_LINES.length)))
  );
  const animatedIndex = (indexBase + tick) % TECH_PROGRESS_LINES.length;
  return TECH_PROGRESS_LINES[animatedIndex];
};

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Helper Subcomponents                                                     */
/* ═══════════════════════════════════════════════════════════════════════════ */

interface ToolbarBtnProps {
  icon: string;
  label: string;
  onClick: () => void;
  active?: boolean;
  showLabel?: boolean;
}

const ToolbarBtn = ({ icon, label, onClick, active, showLabel }: ToolbarBtnProps) => (
  <button
    onClick={onClick}
    className={`transition-all duration-200 flex items-center gap-2.5 ${showLabel ? 'w-full px-3 py-2 rounded-md justify-start hover:bg-brand-primary/10 hover:text-brand-primary' : 'p-2.5 rounded-lg justify-center hover:bg-gray-100'} ${active && !showLabel ? 'bg-brand-primary/20 text-brand-primary-dark border border-brand-primary/40' : 'text-gray-600 border border-transparent'}`}
    title={!showLabel ? label : undefined}
  >
    <i data-lucide={icon} style={{ width: showLabel ? 16 : 18, height: showLabel ? 16 : 18 }}></i>
    {showLabel && <span className="text-sm font-medium">{label}</span>}
  </button>
);

interface ToolbarMoreMenuProps {
  handleExecCommand: (command: string, value?: string | null) => void;
  setZoom: React.Dispatch<React.SetStateAction<number>>;
}

const ToolbarMoreMenu = ({ handleExecCommand, setZoom }: ToolbarMoreMenuProps) => {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const [menuStyle, setMenuStyle] = useState<React.CSSProperties | null>(null);

  const updateMenuPosition = useCallback(() => {
    if (!buttonRef.current) return;
    const rect = buttonRef.current.getBoundingClientRect();
    const menuWidth = 220;
    const rightPadding = 12;
    const left = Math.max(12, Math.min(rect.right - menuWidth, window.innerWidth - menuWidth - rightPadding));
    const top = Math.min(rect.bottom + 6, window.innerHeight - 24);
    setMenuStyle({
      position: 'fixed',
      top: `${top}px`,
      left: `${left}px`,
      width: `${menuWidth}px`
    });
  }, []);

  useEffect(() => {
    if (!open) return;
    updateMenuPosition();
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const reposition = () => updateMenuPosition();
    document.addEventListener('mousedown', handler);
    window.addEventListener('resize', reposition);
    window.addEventListener('scroll', reposition, true);
    return () => {
      document.removeEventListener('mousedown', handler);
      window.removeEventListener('resize', reposition);
      window.removeEventListener('scroll', reposition, true);
    };
  }, [open, updateMenuPosition]);

  const close = () => setOpen(false);

  return (
    <div className="relative shrink-0" ref={ref}>
      <button
        ref={buttonRef}
        onClick={() => setOpen(o => !o)}
        className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold border transition-all duration-200 ${
          open
            ? 'bg-brand-primary text-white border-brand-primary shadow-sm'
            : 'bg-gray-100 text-gray-600 border-gray-200 hover:bg-gray-200 hover:text-gray-900'
        }`}
        title="More formatting tools"
      >
        <i data-lucide="more-horizontal" style={{ width: 15, height: 15 }}></i>
        More
        <i data-lucide={open ? 'chevron-up' : 'chevron-down'} style={{ width: 12, height: 12 }}></i>
      </button>

      {open && menuStyle && createPortal(
        <div className="toolbar-dropdown" style={menuStyle}>
          {/* Formatting */}
          <div className="toolbar-dropdown-group-label">Formatting</div>
          <ToolbarBtn showLabel icon="strikethrough" label="Strikethrough" onClick={() => { handleExecCommand('strikethrough'); close(); }} />
          <ToolbarBtn showLabel icon="superscript" label="Superscript" onClick={() => { handleExecCommand('superscript'); close(); }} />
          <ToolbarBtn showLabel icon="subscript" label="Subscript" onClick={() => { handleExecCommand('subscript'); close(); }} />

          <div className="toolbar-dropdown-separator"></div>

          {/* Block */}
          <div className="toolbar-dropdown-group-label">Block</div>
          <ToolbarBtn showLabel icon="heading-1" label="Heading" onClick={() => { handleExecCommand('formatBlock', 'H2'); close(); }} />
          <ToolbarBtn showLabel icon="pilcrow" label="Paragraph" onClick={() => { handleExecCommand('formatBlock', 'P'); close(); }} />
          <ToolbarBtn showLabel icon="quote" label="Blockquote" onClick={() => { handleExecCommand('formatBlock', 'BLOCKQUOTE'); close(); }} />
          <ToolbarBtn showLabel icon="code" label="Code Block" onClick={() => { handleExecCommand('formatBlock', 'PRE'); close(); }} />

          <div className="toolbar-dropdown-separator"></div>

          {/* Lists */}
          <div className="toolbar-dropdown-group-label">Lists</div>
          <ToolbarBtn showLabel icon="list" label="Bullet List" onClick={() => { handleExecCommand('insertUnorderedList'); close(); }} />
          <ToolbarBtn showLabel icon="list-ordered" label="Numbered List" onClick={() => { handleExecCommand('insertOrderedList'); close(); }} />

          <div className="toolbar-dropdown-separator"></div>

          {/* Alignment */}
          <div className="toolbar-dropdown-group-label">Alignment</div>
          <ToolbarBtn showLabel icon="align-left" label="Align Left" onClick={() => { handleExecCommand('justifyLeft'); close(); }} />
          <ToolbarBtn showLabel icon="align-center" label="Align Center" onClick={() => { handleExecCommand('justifyCenter'); close(); }} />
          <ToolbarBtn showLabel icon="align-right" label="Align Right" onClick={() => { handleExecCommand('justifyRight'); close(); }} />
          <ToolbarBtn showLabel icon="align-justify" label="Justify" onClick={() => { handleExecCommand('justifyFull'); close(); }} />

          <div className="toolbar-dropdown-separator"></div>

          {/* Indent & Zoom */}
          <div className="toolbar-dropdown-group-label">Indent &amp; Zoom</div>
          <div className="flex gap-0.5 px-1 pb-1">
            <ToolbarBtn icon="indent" label="Increase Indent" onClick={() => { handleExecCommand('indent'); close(); }} />
            <ToolbarBtn icon="outdent" label="Decrease Indent" onClick={() => { handleExecCommand('outdent'); close(); }} />
            <ToolbarBtn icon="zoom-in" label="Zoom In" onClick={() => { setZoom(z => Math.min(2, z + 0.1)); close(); }} />
            <ToolbarBtn icon="zoom-out" label="Zoom Out" onClick={() => { setZoom(z => Math.max(0.3, z - 0.1)); close(); }} />
          </div>
        </div>,
        document.body
      )}
    </div>
  );
};

interface SectionItemProps {
  section: any;
  index: number;
  active: boolean;
  onClick: (id: string) => void;
  onMerge: (index: number) => void;
  onRename: (id: string, newTitle: string) => void;
  onTypeChange: (id: string, newType: string) => void;
}

const SectionItem = ({ section, index, active, onClick, onMerge, onRename, onTypeChange }: SectionItemProps) => {
  const [isEditing, setIsEditing] = useState(false);
  const [editTitle, setEditTitle] = useState(section.title);

  const handleBlur = () => {
    setIsEditing(false);
    onRename(section.id, editTitle);
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleBlur();
  };

  return (
    <div
      className={`border-b border-gray-200 transition-all duration-200 ${active ? 'bg-brand-primary-lighter border-l-4 border-brand-primary' : 'hover:bg-gray-50'}`}
    >
      <div
        onClick={() => onClick(section.id)}
        className="p-4 cursor-pointer flex flex-col gap-2"
      >
        <div className="flex justify-between items-start">
          <div className="flex items-center gap-2 flex-1 min-w-0">
            <span className={`text-[10px] uppercase font-bold px-2 py-1 rounded-md ${
              section.type === 'frontmatter' ? 'bg-purple-100 text-purple-700' :
              section.type === 'backmatter' ? 'bg-orange-100 text-orange-700' :
              'bg-brand-primary/20 text-brand-primary-dark'
            }`}>
              {section.type === 'bodymatter' ? 'Body' : section.type === 'frontmatter' ? 'Front' : 'Back'}
            </span>
            {isEditing ? (
              <input
                type="text"
                value={editTitle}
                onChange={(e) => setEditTitle(e.target.value)}
                onBlur={handleBlur}
                onKeyDown={handleKeyDown}
                autoFocus
                className="text-sm font-medium text-gray-900 bg-white border border-brand-primary rounded-md px-2 py-1 w-full outline-none focus:ring-2 focus:ring-brand-primary/50"
                onClick={(e) => e.stopPropagation()}
              />
            ) : (
              <p
                className={`text-sm font-medium truncate ${active ? 'text-brand-primary-dark' : 'text-gray-700'}`}
                onDoubleClick={(e) => {
                  e.stopPropagation();
                  setIsEditing(true);
                }}
                title="Double click to rename"
              >
                {section.title}
              </p>
            )}
          </div>
          <div className="text-xs text-gray-500 font-mono whitespace-nowrap">
            p.{section.startPage}-{section.endPage}
          </div>
        </div>

        {active && (
          <div className="flex gap-2 mt-1" onClick={(e) => e.stopPropagation()}>
            <select
              value={section.type}
              onChange={(e) => onTypeChange(section.id, e.target.value)}
              className="text-xs border border-gray-300 rounded-md px-2 py-1 bg-white text-gray-700 outline-none focus:border-brand-primary focus:ring-2 focus:ring-brand-primary/50"
            >
              <option value="frontmatter">Frontmatter</option>
              <option value="bodymatter">Bodymatter</option>
              <option value="backmatter">Backmatter</option>
            </select>

            {index > 0 && (
              <button
                onClick={() => onMerge(index)}
                className="text-xs bg-red-50 text-red-700 hover:bg-red-100 px-3 py-1 rounded-md flex items-center gap-1.5 transition-all duration-200 border border-red-200"
                title="Merge with previous section"
              >
                <i data-lucide="merge" style={{ width: 12, height: 12 }}></i> Merge Up
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
};

interface MetadataModalProps {
  isOpen: boolean;
  onClose: () => void;
  metadata: any;
  onChange: (field: string, value: string) => void;
}

const MetadataModal = ({ isOpen, onClose, metadata, onChange }: MetadataModalProps) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 backdrop-blur-sm p-4">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-2xl flex flex-col overflow-hidden border border-gray-200" style={{ maxHeight: '80vh' }}>
        <div className="p-4 border-b border-gray-200 flex justify-between items-center bg-brand-light-gray shrink-0">
          <h2 className="text-base font-bold text-gray-900 flex items-center gap-2">
            <i data-lucide="file-json" className="text-brand-primary" style={{ width: 20, height: 20 }}></i>
            Metadata
          </h2>
          <button onClick={onClose} className="text-gray-500 hover:text-gray-700 hover:bg-gray-100 p-2 rounded-lg transition-all duration-200">
            <i data-lucide="x" style={{ width: 20, height: 20 }}></i>
          </button>
        </div>

        <div className="p-5 overflow-y-auto min-h-0 flex-1 flex flex-col gap-4">
          <div className="bg-brand-primary-lighter p-3 rounded-lg text-xs text-brand-primary-dark border border-brand-primary/20 flex gap-2">
            <i data-lucide="info" style={{ width: 16, height: 16 }} className="shrink-0 mt-0.5"></i>
            <p>Metadata for content.opf. Defaults used if empty.</p>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Book Title</label>
            <input
              type="text"
              value={metadata.title || ''}
              onChange={e => onChange('title', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Enter book title..."
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Subtitle</label>
            <input
              type="text"
              value={metadata.subtitle || ''}
              onChange={e => onChange('subtitle', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Subtitle if applicable"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Creator/Author</label>
            <input
              type="text"
              value={metadata.creator || ''}
              onChange={e => onChange('creator', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Author Name"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">File As</label>
            <input
              type="text"
              value={metadata.creatorFileAs || ''}
              onChange={e => onChange('creatorFileAs', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="e.g. Mave, Mary"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Additional Authors</label>
            <textarea
              value={metadata.additionalCreators || ''}
              onChange={e => onChange('additionalCreators', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none h-20 text-sm text-gray-900 resize-none transition-all duration-200"
              placeholder="One per line or Name|role|file-as"
            ></textarea>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Editors / Contributors</label>
            <textarea
              value={metadata.contributors || ''}
              onChange={e => onChange('contributors', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none h-20 text-sm text-gray-900 resize-none transition-all duration-200"
              placeholder="One per line as Name|edt|File As"
            ></textarea>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Publisher</label>
            <input
              type="text"
              value={metadata.publisher || ''}
              onChange={e => onChange('publisher', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Publisher Name"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Date</label>
            <input
              type="date"
              value={metadata.date || ''}
              onChange={e => onChange('date', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Identifier (ISBN/UUID)</label>
            <input
              type="text"
              value={metadata.identifier || ''}
              onChange={e => onChange('identifier', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="978-..."
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Print ISBN</label>
            <input
              type="text"
              value={metadata.isbnPrint || ''}
              onChange={e => onChange('isbnPrint', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Print ISBN"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">eBook ISBN</label>
            <input
              type="text"
              value={metadata.isbnEbook || ''}
              onChange={e => onChange('isbnEbook', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="eBook ISBN"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Edition</label>
            <input
              type="text"
              value={metadata.edition || ''}
              onChange={e => onChange('edition', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Second edition"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Publication Year</label>
            <input
              type="text"
              value={metadata.publicationYear || ''}
              onChange={e => onChange('publicationYear', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="2026"
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Source</label>
            <input
              type="text"
              value={metadata.source || ''}
              onChange={e => onChange('source', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="urn:isbn:..."
            />
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Rights</label>
            <textarea
              value={metadata.rights || ''}
              onChange={e => onChange('rights', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none h-20 text-sm text-gray-900 resize-none transition-all duration-200"
              placeholder="Copyright information..."
            ></textarea>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Description</label>
            <textarea
              value={metadata.description || ''}
              onChange={e => onChange('description', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none h-24 text-sm text-gray-900 resize-none transition-all duration-200"
              placeholder="Book description..."
            ></textarea>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Namespace Type</label>
            <select
              value={metadata.namespace || 'nordic'}
              onChange={e => onChange('namespace', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
            >
              <option value="nordic">Nordic / Accessible (Default)</option>
              <option value="standard">Standard IDPF</option>
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">EPUB Version</label>
            <select
              value={metadata.epubVersion || '3.0'}
              onChange={e => onChange('epubVersion', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
            >
              <option value="3.0">EPUB 3</option>
              <option value="2.0">EPUB 2</option>
            </select>
          </div>

          <div>
            <label className="block text-[10px] font-bold text-gray-700 uppercase tracking-wider mb-2">Cover XHTML Name</label>
            <input
              type="text"
              value={metadata.coverPageName || ''}
              onChange={e => onChange('coverPageName', e.target.value)}
              className="w-full border border-gray-300 bg-white rounded-lg px-3 py-2.5 focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary outline-none text-gray-900 text-sm transition-all duration-200"
              placeholder="Optional: cover.xhtml or copertina.xhtml"
            />
          </div>
        </div>

        <div className="p-4 border-t border-gray-200 flex justify-end gap-3 bg-brand-light-gray shrink-0">
          <button onClick={onClose} className="px-4 py-2.5 bg-white border border-gray-300 text-gray-700 rounded-lg hover:bg-gray-50 font-medium text-sm transition-all duration-200">
            Close
          </button>
          <button onClick={onClose} className="px-4 py-2.5 bg-brand-primary text-white rounded-lg hover:bg-brand-primary-dark font-semibold shadow-lg text-sm transition-all duration-200 hover:scale-[1.02] active:scale-[0.98]">
            Save
          </button>
        </div>
      </div>
    </div>
  );
};

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Main Visual Workspace Editor                                             */
/* ═══════════════════════════════════════════════════════════════════════════ */

function EpubEditor({
  session, onGenerated, onBack,
}: {
  session: SessionState;
  onGenerated: (job: StoredJob) => void;
  onBack: () => void;
}) {
  const [pdfDoc, setPdfDoc] = useState<any>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [fileName, setFileName] = useState<string>("Untitled");

  // Raw Pages from PDF
  const [rawPages, setRawPages] = useState<any[]>([]);

  // Structured Sections
  const [sections, setSections] = useState<any[]>([]);

  const [activeSectionId, setActiveSectionId] = useState<string | null>(null);
  const [activePageIndex, setActivePageIndex] = useState<number>(0); // 0-indexed relative to PDF
  const [pageInput, setPageInput] = useState<string>('1');

  const [loading, setLoading] = useState<boolean>(false);
  const [downloadUrl, setDownloadUrl] = useState<string | null>(null);
  const [downloadName, setDownloadName] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number>(0.75);
  const [pdfZoom, setPdfZoom] = useState<number>(1.0);

  // Progress tracking
  const [progress, setProgress] = useState<any>(null);
  const [progressTick, setProgressTick] = useState<number>(0);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [language, setLanguage] = useState<string>('auto'); // Auto-detect language via LLM
  const [aiMode, setAiMode] = useState<boolean>(false); // Enable LLM-based smart features

  // Metadata State
  const [metadata, setMetadata] = useState<any>({
    title: "",
    subtitle: "",
    creator: "",
    creatorFileAs: "",
    creatorRole: "aut",
    additionalCreators: "",
    contributors: "",
    publisher: "",
    rights: "",
    identifier: "",
    isbnPrint: "",
    isbnEbook: "",
    edition: "",
    publicationYear: "",
    language: "",
    source: "",
    date: new Date().toISOString().split('T')[0],
    description: "",
    namespace: "nordic",
    epubVersion: "3.0",
    coverPageName: ""
  });
  const [showMetadata, setShowMetadata] = useState<boolean>(false);

  // Editor mode: 'simple' (contentEditable) or 'html' (raw HTML textarea)
  const [editorMode, setEditorMode] = useState<'simple' | 'html'>('simple');

  // Refs
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const editorRef = useRef<HTMLDivElement>(null);
  const htmlTextareaRef = useRef<HTMLTextAreaElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const pdfContainerRef = useRef<HTMLDivElement>(null);
  const [localHtml, setLocalHtml] = useState<string>('');

  const [pdfjsLoaded, setPdfjsLoaded] = useState<boolean>(false);
  const [lucideLoaded, setLucideLoaded] = useState<boolean>(false);

  // --- Full XHTML helpers (mirrors backend get_section_attributes + EPUB template) ---
  const getSectionAttributes = (titleVal: string, sectionId: string) => {
    const tl = (titleVal || '').toLowerCase();
    let epubType = 'chapter', role = 'doc-chapter';
    const map: [string[], string, string][] = [
      [['cover'], 'cover', 'doc-cover'],
      [['toc', 'table of contents'], 'toc', 'doc-toc'],
      [['preface'], 'preface', 'doc-preface'],
      [['introduction'], 'introduction', 'doc-introduction'],
      [['prologue'], 'prologue', 'doc-prologue'],
      [['epilogue'], 'epilogue', 'doc-epilogue'],
      [['foreword'], 'foreword', 'doc-foreword'],
      [['appendix'], 'appendix', 'doc-appendix'],
      [['bibliography'], 'bibliography', 'doc-bibliography'],
      [['glossary'], 'glossary', 'doc-glossary'],
      [['index'], 'index', 'doc-index'],
      [['abstract'], 'abstract', 'doc-abstract'],
      [['acknowledgments', 'acknowledgements'], 'acknowledgments', 'doc-acknowledgments'],
      [['colophon'], 'colophon', 'doc-colophon'],
      [['copyright'], 'copyright-page', 'doc-copyright'],
      [['dedication'], 'dedication', 'doc-dedication'],
      [['part'], 'part', 'doc-part'],
    ];
    for (const [keywords, et, r] of map) {
      if (keywords.some(k => tl.includes(k))) { epubType = et; role = r; break; }
    }
    return { id: sectionId, epubType, role };
  };

  const injectBodyContent = (fullXhtml: string, bodyContent: string) => {
    if (!fullXhtml || bodyContent == null) return fullXhtml;
    if (/<section[^>]*>/i.test(fullXhtml)) {
      return fullXhtml.replace(/(<section[^>]*>)([\s\S]*?)(<\/section>)/i, (_, p1, __, p3) => `${p1}\n${bodyContent}\n${p3}`);
    }
    if (/<body[^>]*>/i.test(fullXhtml)) {
      return fullXhtml.replace(/(<body[^>]*>)([\s\S]*?)(<\/body>)/i, (_, p1, __, p3) => `${p1}\n${bodyContent}\n${p3}`);
    }
    return fullXhtml;
  };

  const buildFullXhtml = (section: any) => {
    if (!section) return '';
    const lang = language ? language.split(/[-_]/)[0] : 'en';
    const ns = metadata.namespace || 'nordic';
    const xmlnsAttrs = ns === 'nordic'
      ? `xmlns:nordic="http://www.mtm.se/epub/" xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/#" xml:lang="${lang}" lang="${lang}"`
      : `xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" epub:prefix="z3998: http://www.daisy.org/z3998/2012/vocab/structure/#" lang="${lang}" xml:lang="${lang}"`;

    const chapterId = section.title.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || 'section';
    const attrs = getSectionAttributes(section.title, chapterId);

    let bodyContent = section.content;
    if (bodyContent === null || bodyContent === undefined) {
      const startIndex = section.startPage - 1;
      const endIndex = section.endPage - 1;
      bodyContent = rawPages.slice(startIndex, endIndex + 1).map(p => p.content).join('');
    }

    return `<?xml version='1.0' encoding='utf-8'?>\n<!DOCTYPE html>\n<html ${xmlnsAttrs}>\n<head>\n  <title>${section.title || ''}</title>\n  <link href="Styles/styles.css" rel="stylesheet" type="text/css"/>\n</head>\n<body>\n<section aria-labelledby="${chapterId}_h1" epub:type="${attrs.epubType}" id="${attrs.id}" role="${attrs.role}">\n${bodyContent}\n</section>\n</body>\n</html>`;
  };

  const extractBodyContent = (fullXhtml: string) => {
    const sectionMatch = fullXhtml.match(/<section[^>]*>([\s\S]*?)<\/section>/i);
    if (sectionMatch) return sectionMatch[1].trim();
    const bodyMatch = fullXhtml.match(/<body[^>]*>([\s\S]*?)<\/body>/i);
    if (bodyMatch) return bodyMatch[1].trim();
    return fullXhtml;
  };

  // Initialize from session
  useEffect(() => {
    if (session) {
      setSessionId(session.sessionId);
      setFileName(session.filename.replace(/\.pdf$/i, ''));
      setLanguage(session.language || 'en');
      setRawPages(session.extractedContent || []);
      
      const initialSections = session.sections.map((s, idx) => ({
        id: s.id || crypto.randomUUID(),
        title: s.title.match(/^\d{3}_/) ? s.title : `${String(idx + 1).padStart(3, '0')}_${s.title}`,
        type: s.type,
        startPage: s.startPage,
        endPage: s.endPage,
        content: s.content || null,
        fullXhtml: s.fullXhtml || null
      }));
      setSections(initialSections);
      
      if (initialSections.length > 0) {
        setActiveSectionId(initialSections[0].id);
      }
      
      setFileUrl(`/pdf2epub/uploads/${session.filename}`);
      
      setMetadata((prev: any) => ({
        ...prev,
        title: session.title || session.filename.replace(/\.pdf$/i, ''),
        language: session.language || 'en',
      }));
    }
  }, [session]);

  // Load PDF document from fileUrl
  useEffect(() => {
    if (!pdfjsLoaded || !fileUrl) return;
    const loadPdf = async () => {
      try {
        const pdfjs = (window as any).pdfjsLib;
        if (!pdfjs) return;
        const loadingTask = pdfjs.getDocument({ url: fileUrl, withCredentials: true });
        const pdf = await loadingTask.promise;
        setPdfDoc(pdf);
      } catch (err) {
        console.error("Error loading PDF:", err);
      }
    };
    loadPdf();
  }, [pdfjsLoaded, fileUrl]);

  // Load Tailwind CDN
  useEffect(() => {
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = 'https://cdn.jsdelivr.net/npm/tailwindcss@2.2.19/dist/tailwind.min.css';
    link.id = 'dynamic-tailwind';
    document.head.appendChild(link);

    return () => {
      const el = document.getElementById('dynamic-tailwind');
      if (el) el.remove();
    };
  }, []);

  // Load PDFJS from CDN
  useEffect(() => {
    if (!(window as any).pdfjsLib) {
      const script = document.createElement('script');
      script.src = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.min.js';
      script.async = true;
      script.onload = () => {
        const pdfjs = (window as any).pdfjsLib;
        pdfjs.GlobalWorkerOptions.workerSrc = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js';
        setPdfjsLoaded(true);
      };
      document.body.appendChild(script);
    } else {
      setPdfjsLoaded(true);
    }
  }, []);

  // Load Lucide Icons from CDN
  useEffect(() => {
    if (!(window as any).lucide) {
      const script = document.createElement('script');
      script.src = 'https://unpkg.com/lucide@0.321.0/dist/umd/lucide.min.js';
      script.async = true;
      script.onload = () => {
        setLucideLoaded(true);
      };
      document.body.appendChild(script);
    } else {
      setLucideLoaded(true);
    }
  }, []);

  // Run lucide icon replacement after every render
  useEffect(() => {
    if (lucideLoaded) {
      (window as any).lucide?.createIcons();
    }
  });

  // Progress Tick incrementer
  useEffect(() => {
    if (!progress || progress.stage === 'complete' || progress.stage === 'error' || progress.stage === 'cancelled') {
      return;
    }
    const interval = setInterval(() => {
      setProgressTick(tick => tick + 1);
    }, 1200);

    return () => clearInterval(interval);
  }, [progress]);

  // --- PDF Rendering Logic ---
  const renderPage = useCallback(async (pageNum: number) => {
    if (!pdfDoc || !canvasRef.current) return;

    try {
      const page = await pdfDoc.getPage(pageNum);
      const viewport = page.getViewport({ scale: 1.5 * pdfZoom });
      const canvas = canvasRef.current;
      const context = canvas.getContext('2d');
      if (!context) return;

      canvas.height = viewport.height;
      canvas.width = viewport.width;

      const renderContext = {
        canvasContext: context,
        viewport: viewport
      };

      await page.render(renderContext).promise;
    } catch (error) {
      console.error("Error rendering PDF page:", error);
    }
  }, [pdfDoc, pdfZoom]);

  // Sync View when Active Page Changes or PDF doc is loaded
  useEffect(() => {
    if (pdfDoc && activePageIndex >= 0) {
      renderPage(activePageIndex + 1);
    }

    // Sync Editor: Switch Section & Scroll
    if (sections.length > 0) {
      const targetSection = sections.find(s =>
        (activePageIndex + 1) >= s.startPage && (activePageIndex + 1) <= s.endPage
      );

      if (targetSection) {
        if (targetSection.id !== activeSectionId) {
          setActiveSectionId(targetSection.id);
        }

        setTimeout(() => {
          const container = scrollContainerRef.current;
          const element = document.getElementById('page' + activePageIndex) ||
                          document.getElementById('page-' + activePageIndex) ||
                          document.getElementById('page-' + (activePageIndex + 1)) ||
                          document.getElementById('page' + (activePageIndex + 1));

          if (element && container) {
            const containerRect = container.getBoundingClientRect();
            const elementRect = element.getBoundingClientRect();
            const offset = elementRect.top - containerRect.top;

            container.scrollTo({
              top: container.scrollTop + offset,
              behavior: 'smooth'
            });
          }
        }, 100);
      }
    }
  }, [activePageIndex, pdfDoc, renderPage, sections]);

  useEffect(() => {
    if (activeSectionId && sections.length > 0) {
      const section = sections.find(s => s.id === activeSectionId);
      if (section) {
        let contentToRender = section.content;
        if (contentToRender === null || contentToRender === undefined) {
          const startIndex = section.startPage - 1;
          const endIndex = section.endPage - 1;
          contentToRender = rawPages.slice(startIndex, endIndex + 1)
            .map(p => p.content)
            .join('');
        }

        if (editorRef.current && editorMode === 'simple') {
          editorRef.current.innerHTML = contentToRender;
        }

        if (editorMode === 'html') {
          let xhtml = section.fullXhtml;
          if (!xhtml) {
            xhtml = buildFullXhtml({ ...section, content: contentToRender });
          } else {
            xhtml = injectBodyContent(xhtml, contentToRender) || xhtml;
          }
          setLocalHtml(xhtml);
        }
      }
    }
  }, [activeSectionId, editorMode]);

  // Update page input when active page changes
  useEffect(() => {
    setPageInput((activePageIndex + 1).toString());
  }, [activePageIndex]);

  // --- Logic Helpers ---
  const handleSplit = () => {
    const splitAtPage = activePageIndex + 1; // 1-based
    let splitOccurred = false;
    const newSections = [];

    for (const section of sections) {
      if (splitAtPage > section.startPage && splitAtPage <= section.endPage) {
        // Split within a section
        const firstHalf = {
          ...section,
          endPage: splitAtPage - 1,
          content: null
        };

        const secondHalf = {
          id: crypto.randomUUID(),
          title: `Section ${splitAtPage}`,
          type: section.type,
          startPage: splitAtPage,
          endPage: section.endPage,
          content: null
        };

        newSections.push(firstHalf, secondHalf);
        splitOccurred = true;
        setTimeout(() => setActiveSectionId(secondHalf.id), 0);
      } else if (splitAtPage === section.startPage && section.endPage > section.startPage) {
        // Split at start of a multi-page section
        const firstPage = {
          id: crypto.randomUUID(),
          title: `Section ${splitAtPage}`,
          type: section.type,
          startPage: splitAtPage,
          endPage: splitAtPage,
          content: null
        };

        const rest = {
          ...section,
          id: crypto.randomUUID(),
          startPage: splitAtPage + 1,
          content: null
        };

        newSections.push(firstPage, rest);
        splitOccurred = true;
        setTimeout(() => setActiveSectionId(firstPage.id), 0);
      } else {
        newSections.push(section);
      }
    }

    if (!splitOccurred) {
      alert("Cannot split here. Go to a page in the middle of a section, or to the first page of a multi-page section.");
    } else {
      const renumbered = newSections.map((s, idx) => ({
        ...s,
        title: `${String(idx + 1).padStart(3, '0')}_${s.title.replace(/^\d{3}_/, '')}`
      }));
      setSections(renumbered);
      setDownloadUrl(null);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    setLoading(true);
    setProgressTick(0);
    setFileName(file.name.replace(/\.pdf$/i, ''));
    setDownloadUrl(null);

    const newSessionId = crypto.randomUUID();
    setSessionId(newSessionId);

    try {
      await pdfToEpubApi.uploadPdf(file, {
        sessionId: newSessionId,
        language: language,
        aiMode: aiMode,
      });

      let consecutiveFailures = 0;
      const pollInterval = setInterval(async () => {
        try {
          const status = await pdfToEpubApi.getStatus(newSessionId);
          consecutiveFailures = 0; // reset on success

          if (status.status === 'processing' && status.progress) {
            setProgress({
              stage: status.progress.stage,
              percentage: status.progress.percentage,
              message: status.progress.message,
            });
          } else if (status.status === 'complete') {
            clearInterval(pollInterval);
            setProgress({ stage: 'complete', percentage: 100, message: 'Processing complete' });

            const pdfjs = (window as any).pdfjsLib;
            if (pdfjs && status.url) {
              const absoluteUrl = `/pdf2epub${status.url}`;
              setFileUrl(absoluteUrl);
              const loadingTask = pdfjs.getDocument({
                url: absoluteUrl,
                withCredentials: true
              });
              const pdf = await loadingTask.promise;
              setPdfDoc(pdf);
            }

            setRawPages(status.structure ?? []);
            if (status.detected_language) {
              setLanguage(status.detected_language);
            }

            const processedSections = (status.suggested_sections ?? []).map((s: any, idx: number) => ({
              ...s,
              id: crypto.randomUUID(),
              title: `${String(idx + 1).padStart(3, '0')}_${s.title}`,
              content: null,
            }));
            setSections(processedSections);

            if (processedSections.length > 0) {
              setActiveSectionId(processedSections[0].id);
            }

            setLoading(false);
            setTimeout(() => setProgress(null), 2000);
          } else if (status.status === 'cancelled') {
            clearInterval(pollInterval);
            setProgress({ stage: 'cancelled', percentage: 0, message: 'Processing cancelled' });
            setLoading(false);
            setTimeout(() => { setProgress(null); setSessionId(null); }, 2000);
          } else if (status.status === 'error') {
            clearInterval(pollInterval);
            setLoading(false);
            setProgress(null);
            alert('Processing failed: ' + (status.error ?? 'Unknown error'));
          }
        } catch (pollErr) {
          consecutiveFailures++;
          console.warn(`Polling error (attempt ${consecutiveFailures}):`, pollErr);
          if (consecutiveFailures >= 15) {
            clearInterval(pollInterval);
            setLoading(false);
            setProgress(null);
            console.error('Polling failed after 15 consecutive errors:', pollErr);
            alert('Connection lost or processing failed on server.');
          }
        }
      }, 1500);
    } catch (err: any) {
      console.error(err);
      alert("Upload failed: " + (err.message || 'Unknown error'));
      setProgress(null);
      setSessionId(null);
      setLoading(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const file = e.dataTransfer.files[0];
    if (!file || !file.name.toLowerCase().endsWith('.pdf')) {
      alert('Please drop a PDF file.');
      return;
    }
    const fakeEvent = { target: { files: [file] } } as any;
    handleFileUpload(fakeEvent);
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleMerge = (index: number) => {
    if (index <= 0) return;

    setSections(prev => {
      const prevSection = prev[index - 1];
      const currSection = prev[index];

      const mergedSection = {
        ...prevSection,
        endPage: currSection.endPage,
        content: null
      };

      const newSections = [...prev];
      newSections.splice(index - 1, 2, mergedSection);

      const renumbered = newSections.map((s, idx) => ({
        ...s,
        title: `${String(idx + 1).padStart(3, '0')}_${s.title.replace(/^\d{3}_/, '')}`
      }));

      setActiveSectionId(mergedSection.id);
      setDownloadUrl(null);
      return renumbered;
    });
  };

  const handleRename = (id: string, newTitle: string) => {
    setSections(prev => {
      const updated = prev.map(s => s.id === id ? { ...s, title: newTitle } : s);
      return updated.map((s, idx) => ({
        ...s,
        title: `${String(idx + 1).padStart(3, '0')}_${s.title.replace(/^\d{3}_/, '')}`
      }));
    });
    setDownloadUrl(null);
  };

  const handleTypeChange = (id: string, newType: string) => {
    setSections(prev => prev.map(s => s.id === id ? { ...s, type: newType } : s));
    setDownloadUrl(null);
  };

  const handleEditorInput = (e: any) => {
    const newContent = e.target.innerHTML;
    setSections(prev => prev.map(s => s.id === activeSectionId ? { ...s, content: newContent } : s));
    setDownloadUrl(null);
  };

  const handleHtmlInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setLocalHtml(e.target.value);
    setDownloadUrl(null);
  };

  const toggleEditorMode = () => {
    const section = sections.find(s => s.id === activeSectionId);
    if (!section) return;

    if (editorMode === 'simple') {
      const currentContent = editorRef.current ? editorRef.current.innerHTML : (section.content || '');
      let xhtml = section.fullXhtml;

      if (!xhtml) {
        xhtml = buildFullXhtml({ ...section, content: currentContent });
      } else {
        xhtml = injectBodyContent(xhtml, currentContent) || xhtml;
      }

      setSections(prev => prev.map(s => s.id === activeSectionId ? { ...s, content: currentContent, fullXhtml: xhtml } : s));
      setLocalHtml(xhtml);
      setEditorMode('html');
    } else {
      const bodyContent = extractBodyContent(localHtml);
      setSections(prev => prev.map(s => s.id === activeSectionId ? {
        ...s,
        content: bodyContent,
        fullXhtml: localHtml
      } : s));
      setEditorMode('simple');
    }
  };

  const handleExecCommand = (command: string, value: string | null = null) => {
    if (editorRef.current) editorRef.current.focus();
    if (command === 'insertUnorderedList') {
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        const range = sel.getRangeAt(0);
        const container = range.commonAncestorContainer;
        const block = (container.nodeType === 3 ? container.parentElement : container) as HTMLElement | null;
        const existingList = block && typeof block.closest === 'function' ? block.closest('ul') : null;
        if (existingList) {
          const items = Array.from(existingList.querySelectorAll('li'));
          const frag = document.createDocumentFragment();
          items.forEach((li: any) => {
            const p = document.createElement('p');
            p.innerHTML = li.innerHTML;
            frag.appendChild(p);
          });
          existingList.parentNode?.replaceChild(frag, existingList);
        } else {
          document.execCommand('insertUnorderedList', false, undefined);
        }
      } else {
        document.execCommand('insertUnorderedList', false, undefined);
      }
    } else if (command === 'insertOrderedList') {
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        const range = sel.getRangeAt(0);
        const container = range.commonAncestorContainer;
        const block = (container.nodeType === 3 ? container.parentElement : container) as HTMLElement | null;
        const existingList = block && typeof block.closest === 'function' ? block.closest('ol') : null;
        if (existingList) {
          const items = Array.from(existingList.querySelectorAll('li'));
          const frag = document.createDocumentFragment();
          items.forEach((li: any) => {
            const p = document.createElement('p');
            p.innerHTML = li.innerHTML;
            frag.appendChild(p);
          });
          existingList.parentNode?.replaceChild(frag, existingList);
        } else {
          document.execCommand('insertOrderedList', false, undefined);
        }
      } else {
        document.execCommand('insertOrderedList', false, undefined);
      }
    } else if (command === 'formatBlock' && value === 'BLOCKQUOTE') {
      const sel = window.getSelection();
      if (sel && sel.rangeCount > 0) {
        const range = sel.getRangeAt(0);
        const container = range.commonAncestorContainer;
        const block = (container.nodeType === 3 ? container.parentElement : container) as HTMLElement | null;
        const existingBq = block && typeof block.closest === 'function' ? block.closest('blockquote') : null;
        if (existingBq) {
          const frag = document.createDocumentFragment();
          while (existingBq.firstChild) frag.appendChild(existingBq.firstChild);
          existingBq.parentNode?.replaceChild(frag, existingBq);
        } else {
          document.execCommand('formatBlock', false, 'BLOCKQUOTE');
        }
      } else {
        document.execCommand('formatBlock', false, 'BLOCKQUOTE');
      }
    } else {
      document.execCommand(command, false, value ?? undefined);
    }
    if (editorRef.current) {
      handleEditorInput({ target: editorRef.current });
    }
  };

  const handleCancel = async (cancelSessionId: string | null) => {
    if (!cancelSessionId) return;
    try {
      await pdfToEpubApi.cancel(cancelSessionId);
      setProgress((prev: any) => prev ? { ...prev, stage: 'cancelled', message: 'Processing cancelled' } : null);
    } catch (err) {
      console.error('Cancel failed:', err);
    }
  };

  const buildPayloadSections = () => sections.map(section => {
    let finalContent = section.content;
    let finalXhtml = section.fullXhtml;

    if (editorMode === 'simple' && section.id === activeSectionId && editorRef.current) {
      finalContent = editorRef.current.innerHTML;
    } else if (editorMode === 'html' && section.id === activeSectionId) {
      finalXhtml = localHtml;
      finalContent = extractBodyContent(localHtml);
    }

    if (finalContent === null || finalContent === undefined) {
      const startIndex = section.startPage - 1;
      const endIndex = section.endPage - 1;
      finalContent = rawPages.slice(startIndex, endIndex + 1)
        .map(p => p.content)
        .join('');
    }

    if (!finalXhtml) {
      finalXhtml = buildFullXhtml({ ...section, content: finalContent });
    } else if (!(editorMode === 'html' && section.id === activeSectionId)) {
      finalXhtml = injectBodyContent(finalXhtml, finalContent) || finalXhtml;
    }

    return {
      title: section.title,
      type: section.type,
      content: finalContent,
      fullXhtml: finalXhtml
    };
  });

  const handleGenerate = async () => {
    setLoading(true);

    try {
      const payloadSections = buildPayloadSections();
      const result = await pdfToEpubApi.generateEpub({
        title: fileName,
        sections: payloadSections,
        filename: session.filename,
        language: language,
        session_id: sessionId ?? undefined,
        metadata: {
          ...metadata,
          title: metadata.title || fileName,
          language: metadata.language || language
        }
      });

      if (result.download_url) {
        setDownloadUrl(result.download_url);
        setDownloadName(result.download_name || null);
        
        onGenerated({
          job_id: session.sessionId,
          filename: session.filename,
          status: 'completed',
          job_type: 'pdf_to_epub',
          created_at: new Date().toISOString(),
          s3_url: result.s3_url,
          output_filename: result.download_name,
        });
      } else {
        alert("EPUB Generation failed.");
      }
    } catch (err: any) {
      alert("Generation failed: " + (err.response?.data?.error || err.message));
    } finally {
      setLoading(false);
    }
  };

  const handleDownload = () => {
    if (!downloadUrl) return;
    const finalUrl = downloadUrl.startsWith('/pdf2epub') ? downloadUrl : `/pdf2epub${downloadUrl}`;

    fetch(finalUrl, {
      credentials: 'include'
    })
      .then(response => {
        if (!response.ok) throw new Error('Download failed');
        return response.blob();
      })
      .then(blob => {
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.style.display = 'none';
        a.href = url;
        a.download = downloadName || (fileName + '.epub');
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(url);
        document.body.removeChild(a);
      })
      .catch(err => {
        console.error('Download error:', err);
        alert('Download failed. Please try again.');
      });
  };

  const prevPage = () => setActivePageIndex(p => Math.max(0, p - 1));
  const nextPage = () => setActivePageIndex(p => Math.min((rawPages.length || 1) - 1, p + 1));

  return (
    <div className="flex flex-col app-shell w-full h-full bg-brand-light-gray" style={{ minHeight: '100vh', maxHeight: '100vh', overflow: 'hidden' }}>
      <style dangerouslySetInnerHTML={{ __html: combinedStyles }} />
      
      {/* Header */}
      <header className="bg-white border-b border-gray-200 p-4 flex justify-between items-center gap-4 flex-wrap shadow-sm z-10 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <button className="flex items-center gap-1.5 px-3 py-2 text-xs font-semibold text-gray-500 hover:text-gray-900 bg-gray-100 hover:bg-gray-200 border border-gray-200 rounded-lg transition-all" onClick={onBack} title="Go back">
            <i data-lucide="chevron-left" style={{ width: 14, height: 14 }}></i> Back
          </button>
          <div className="font-bold text-gray-800 text-sm truncate max-w-[200px]" title={fileName}>{fileName}</div>
        </div>

        <div className="flex gap-3 items-center flex-wrap justify-end">
          {language && language !== 'auto' && (
            <div className="flex items-center bg-gray-50 rounded-lg px-3 py-2 border border-gray-200" title="Auto-detected document language">
              <i data-lucide="languages" className="text-brand-primary mr-2" style={{ width: 16, height: 16 }}></i>
              <span className="text-xs font-medium text-gray-700">{language}</span>
            </div>
          )}

          {downloadUrl && (
            <button
              onClick={handleDownload}
              className="flex items-center gap-2 bg-green-600 hover:bg-green-500 px-4 py-2 rounded-lg text-xs font-semibold transition-all duration-200 shadow-lg hover:shadow-xl hover:scale-[1.02] active:scale-[0.98] text-white"
            >
              <i data-lucide="download" style={{ width: 16, height: 16 }}></i> Download EPUB
            </button>
          )}

          <button
            onClick={() => setShowMetadata(true)}
            className="bg-gray-50 hover:bg-gray-100 text-gray-700 hover:text-gray-900 px-4 py-2 rounded-lg text-xs font-medium transition-all duration-200 flex items-center gap-2 border border-gray-200"
            title="Edit Metadata"
          >
            <i data-lucide="file-json" style={{ width: 16, height: 16 }}></i> Metadata
          </button>

          <label className="flex items-center gap-2 px-3 py-2 bg-gray-50 hover:bg-gray-100 border border-gray-200 rounded-lg cursor-pointer text-xs font-medium text-gray-700 transition-all duration-200" title="Enable AI for smart layout detection">
            <input 
              type="checkbox" 
              className="h-4 w-4 text-brand-primary border-gray-300 rounded focus:ring-brand-primary cursor-pointer"
              checked={aiMode}
              onChange={(e) => setAiMode(e.target.checked)}
            />
            AI Mode
          </label>

          <label className="flex items-center gap-2 px-4 py-2 rounded-lg cursor-pointer text-xs font-semibold transition-all duration-200 shadow-lg hover:shadow-xl hover:scale-[1.02] active:scale-[0.98] text-white bg-brand-primary hover:bg-brand-primary-dark" title="Upload PDF to begin">
            <i data-lucide="upload" style={{ width: 16, height: 16 }}></i> {loading ? 'Processing...' : 'Upload PDF'}
            <input type="file" accept=".pdf" onChange={handleFileUpload} className="hidden" disabled={loading} />
          </label>
          
          {sections.length > 0 && (
            <button onClick={handleGenerate} disabled={loading} className="bg-purple-600 hover:bg-purple-500 px-4 py-2 rounded-lg text-xs font-semibold transition-all duration-200 shadow-lg hover:shadow-xl hover:scale-[1.02] active:scale-[0.98] text-white">
              {downloadUrl ? 'Regenerate EPUB' : 'Generate EPUB'}
            </button>
          )}
        </div>
      </header>

      {/* Progress Bar */}
      {progress && (
        <div className="compact-progress-shell px-6 py-3 shrink-0">
          <div className="flex items-center gap-4">
            <div className="flex-1 min-w-0">
              <div className="flex items-center justify-between gap-4 mb-2">
                <div className="min-w-0">
                  <p className="text-sm font-semibold text-gray-800 truncate">
                    {getUnifiedProgressTitle(progress)}
                  </p>
                  <p className="text-xs uppercase progress-techline text-brand-primary-dark font-mono truncate" style={{ opacity: 0.9 }}>
                    {getUnifiedProgressDetail(progress, progressTick)}
                  </p>
                </div>
                <span className="text-sm text-brand-primary-dark font-semibold font-mono shrink-0">
                  {progress.percentage}%
                </span>
              </div>
              <div className="brand-progress-track">
                <div
                  className="brand-progress-fill"
                  style={{
                    width: `${progress.percentage}%`,
                    background: progress.stage === 'error'
                      ? 'linear-gradient(90deg, #f87171 0%, #dc2626 100%)'
                      : progress.stage === 'cancelled'
                        ? 'linear-gradient(90deg, #9ca3af 0%, #6b7280 100%)'
                        : progress.stage === 'complete'
                          ? 'linear-gradient(90deg, #34d399 0%, #059669 100%)'
                          : undefined
                  }}
                ></div>
              </div>
            </div>
            {progress.stage !== 'complete' && progress.stage !== 'error' && progress.stage !== 'cancelled' && (
              <button
                onClick={() => handleCancel(sessionId)}
                className="bg-red-500 hover:bg-red-600 text-white px-4 py-2 rounded-lg text-xs font-medium transition-all duration-200 hover:scale-[1.02] active:scale-[0.98] shrink-0"
              >
                Cancel
              </button>
            )}
          </div>
        </div>
      )}

      {/* Workspace */}
      <div className="workspace-shell flex flex-1 overflow-hidden min-h-0 min-w-0">
        {/* Sidebar */}
        <aside className="sidebar-pane w-80 bg-white border-r border-gray-200 flex flex-col shrink-0 shadow-sm">
          <div className="p-4 bg-brand-light-gray border-b border-gray-200 text-xs font-bold text-gray-700 uppercase tracking-wider flex justify-between items-center shrink-0">
            <span>Book Structure</span>
            <span className="text-[10px] bg-white px-2 py-1 rounded-md text-brand-primary-dark font-semibold border border-gray-200">{sections.length} Sections</span>
          </div>
          <div className="flex-1 overflow-y-auto min-h-0">
            {['frontmatter', 'bodymatter', 'backmatter'].map(type => {
              const typeSections = sections.filter(s => s.type === type);
              const label = type === 'frontmatter' ? 'Front Matter' : type === 'bodymatter' ? 'Body Matter' : 'Back Matter';
              const bgClass = type === 'frontmatter' ? 'bg-purple-50 text-purple-700 border-purple-100' : type === 'bodymatter' ? 'bg-brand-primary-lighter text-brand-primary-dark border-brand-primary/20' : 'bg-orange-50 text-orange-700 border-orange-100';

              return (
                <div key={type} className="border-b border-gray-200">
                  <div className={`px-4 py-3 text-xs font-bold uppercase tracking-wider ${bgClass} flex justify-between items-center sticky top-0 z-10 border-b`}>
                    {label}
                    <span className="opacity-70 font-semibold">{typeSections.length}</span>
                  </div>
                  <div>
                    {typeSections.map((section) => (
                      <SectionItem
                        key={section.id}
                        section={section}
                        index={sections.indexOf(section)}
                        active={section.id === activeSectionId}
                        onClick={(id) => {
                          setActiveSectionId(id);
                          const s = sections.find(sec => sec.id === id);
                          if (s) setActivePageIndex(s.startPage - 1);
                        }}
                        onMerge={handleMerge}
                        onRename={handleRename}
                        onTypeChange={handleTypeChange}
                      />
                    ))}
                    {typeSections.length === 0 && (
                      <div className="p-4 text-center text-gray-400 text-xs italic">
                        No sections in {label}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}

            {sections.length === 0 && (
              <div className="p-8 text-center text-gray-400 text-sm">
                <i data-lucide="upload-cloud" style={{ width: 48, height: 48 }} className="mx-auto mb-3 opacity-30"></i>
                <p className="font-medium">Upload a PDF to see the structure here.</p>
              </div>
            )}
          </div>
        </aside>

        {/* Main Split View */}
        <main className="workspace-main flex-1 flex overflow-hidden bg-gray-100 min-w-0 min-h-0">
          {/* PDF Viewer (Left) */}
          <div className="pdf-pane flex-1 border-r border-gray-300 flex flex-col bg-gray-200 relative min-w-0 min-h-0"
            onDrop={handleDrop}
            onDragOver={handleDragOver}
          >
            {/* PDF Toolbar */}
            <div className="bg-white border-b border-gray-200 px-4 py-2 flex items-center justify-between shadow-sm z-20 shrink-0">
              <div className="flex items-center gap-1.5 bg-gray-100 rounded-lg p-1 border border-gray-200">
                <button onClick={prevPage} className="p-1.5 hover:bg-white hover:shadow-xs rounded-md text-gray-600 transition-all" title="Previous Page">
                  <i data-lucide="chevron-left" style={{ width: 18, height: 18 }}></i>
                </button>
                <div className="flex items-center gap-1 px-2">
                  <input 
                    type="number" 
                    min="1" 
                    max={rawPages.length} 
                    value={pageInput} 
                    onChange={(e) => setPageInput(e.target.value)} 
                    onKeyDown={(e) => { if (e.key === 'Enter') { const num = parseInt((e.target as HTMLInputElement).value); if (!isNaN(num) && num >= 1 && num <= rawPages.length) setActivePageIndex(num - 1); } }} 
                    onBlur={(e) => { const num = parseInt(e.target.value); if (!isNaN(num) && num >= 1 && num <= rawPages.length) setActivePageIndex(num - 1); }} 
                    className="bg-white text-brand-primary text-center w-10 py-0.5 border border-gray-200 rounded text-xs font-bold outline-none focus:border-brand-primary" 
                  />
                  <span className="text-gray-400 font-medium text-xs">/ {rawPages.length || 0}</span>
                </div>
                <button onClick={nextPage} className="p-1.5 hover:bg-white hover:shadow-xs rounded-md text-gray-600 transition-all" title="Next Page">
                  <i data-lucide="chevron-right" style={{ width: 18, height: 18 }}></i>
                </button>
              </div>

              <div className="flex items-center gap-2">
                <div className="flex items-center bg-gray-100 rounded-lg p-1 border border-gray-200">
                  <button onClick={() => setPdfZoom(z => Math.max(0.2, z - 0.1))} className="p-1.5 hover:bg-white hover:shadow-xs rounded-md text-gray-600 transition-all" title="Zoom Out">
                    <i data-lucide="minus" style={{ width: 16, height: 16 }}></i>
                  </button>
                  <span className="text-xs font-mono font-bold text-gray-700 min-w-[3.5rem] text-center">{Math.round(pdfZoom * 100)}%</span>
                  <button onClick={() => setPdfZoom(z => Math.min(3.0, z + 0.1))} className="p-1.5 hover:bg-white hover:shadow-xs rounded-md text-gray-600 transition-all" title="Zoom In">
                    <i data-lucide="plus" style={{ width: 16, height: 16 }}></i>
                  </button>
                </div>
                <button 
                  onClick={() => setPdfZoom(1.0)} 
                  className="p-1.5 bg-gray-100 hover:bg-gray-200 border border-gray-200 rounded-lg text-gray-600 transition-all"
                  title="Reset Zoom to 100%"
                >
                  <i data-lucide="refresh-cw" style={{ width: 16, height: 16 }}></i>
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-auto flex items-start justify-center bg-brand-light-gray/50 p-6 relative group" 
                 ref={pdfContainerRef}
                 style={{ 
                     backgroundImage: 'radial-gradient(#e5e7eb 1px, transparent 1px)',
                     backgroundSize: '20px 20px'
                 }}>
              {pdfDoc ? (
                <div className="relative transition-transform duration-300 ease-out p-1">
                  <canvas ref={canvasRef} className="shadow-[0_20px_50px_rgba(0,0,0,0.15)] max-w-full rounded-sm border border-gray-300 bg-white" />
                  <div className="absolute -left-4 top-0 bottom-0 w-[1px] bg-brand-primary/20"></div>
                  <div className="absolute -right-4 top-0 bottom-0 w-[1px] bg-brand-primary/20"></div>
                </div>
              ) : (
                <div className="flex flex-col items-center justify-center h-full text-gray-400 text-center animate-pulse">
                  <div className="w-20 h-20 bg-white rounded-3xl shadow-sm border border-gray-100 flex items-center justify-center mb-6">
                    <i data-lucide="file-text" style={{ width: 40, height: 40 }} className="text-brand-primary opacity-40"></i>
                  </div>
                  <p className="text-xl font-bold text-gray-700">No PDF Preview</p>
                  <p className="text-xs text-gray-500 mt-2 max-w-[240px]">Upload a document to start your professional conversion journey</p>
                </div>
              )}

              {/* Split Action Button */}
              {sections.length > 0 && (
                <div className="absolute top-4 left-1/2 -translate-x-1/2 z-30">
                  <button
                    onClick={handleSplit}
                    className="bg-brand-primary hover:bg-brand-primary-dark text-white px-6 py-2.5 rounded-full shadow-[0_10px_25px_-5px_rgba(239,170,70,0.4)] flex items-center gap-3 text-xs font-bold transition-all duration-300 hover:scale-105 active:scale-95 border-2 border-white/20 backdrop-blur-md opacity-40 hover:opacity-100"
                    title={`Split section at page ${activePageIndex + 1}`}
                  >
                    <i data-lucide="scissors" style={{ width: 14, height: 14 }}></i> Split Section p.{activePageIndex + 1}
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Editor (Right) */}
          <div className="editor-pane flex-1 bg-white flex flex-col relative min-w-0 min-h-0">
            {/* Editor Toolbar */}
            <div className="bg-brand-light-gray border-b border-gray-200 shrink-0 relative">
              <div className="toolbar-scroll flex items-center gap-1 px-3 py-2 min-w-0">
                {/* Editor Mode Toggle */}
                <div className="flex items-center bg-gray-100 rounded-lg overflow-hidden border border-gray-200 shrink-0">
                  <button
                    onClick={() => { if (editorMode !== 'simple') toggleEditorMode(); }}
                    className={`px-3 py-1.5 text-xs font-bold transition-all duration-200 ${editorMode === 'simple' ? 'bg-brand-primary text-white shadow-sm' : 'text-gray-500 hover:text-gray-900'}`}
                    title="Visual preview mode"
                  >
                    Visual
                  </button>
                  <button
                    onClick={() => { if (editorMode !== 'html') toggleEditorMode(); }}
                    className={`px-3 py-1.5 text-xs font-bold transition-all duration-200 ${editorMode === 'html' ? 'bg-brand-primary text-white shadow-sm' : 'text-gray-500 hover:text-gray-900'}`}
                    title="Edit raw XHTML source"
                  >
                    XHTML
                  </button>
                </div>

                {editorMode === 'simple' && (
                  <>
                    <div className="w-px h-6 bg-gray-300 mx-1 shrink-0"></div>
                    <div className="flex items-center gap-0.5 shrink-0">
                      <ToolbarBtn icon="bold" label="Bold" onClick={() => handleExecCommand('bold')} />
                      <ToolbarBtn icon="italic" label="Italic" onClick={() => handleExecCommand('italic')} />
                      <ToolbarBtn icon="underline" label="Underline" onClick={() => handleExecCommand('underline')} />
                    </div>
                    <div className="w-px h-6 bg-gray-300 mx-1 shrink-0"></div>
                    <div className="flex items-center gap-0.5 shrink-0">
                      <ToolbarBtn icon="zoom-out" label="Zoom Out" onClick={() => setZoom(z => Math.max(0.3, z - 0.1))} />
                      <span className="text-xs text-gray-500 font-mono px-1 min-w-[3rem] text-center">{Math.round(zoom * 100)}%</span>
                      <ToolbarBtn icon="zoom-in" label="Zoom In" onClick={() => setZoom(z => Math.min(2, z + 0.1))} />
                    </div>
                    <div className="w-px h-6 bg-gray-300 mx-1 shrink-0"></div>
                    <ToolbarMoreMenu handleExecCommand={handleExecCommand} setZoom={setZoom} />
                  </>
                )}
                {editorMode === 'html' && (
                  <span className="text-xs text-gray-500 font-medium px-2 shrink-0 flex items-center gap-1">
                    <i data-lucide="code" className="inline" style={{ width: 14, height: 14 }}></i> XHTML Source Editor
                  </span>
                )}
              </div>
            </div>

            {/* Editor Surface */}
            <div className="flex-1 overflow-auto p-6 relative bg-white" ref={scrollContainerRef}>
              {editorMode === 'simple' ? (
                <div
                  ref={editorRef}
                  contentEditable={sections.length > 0}
                  onInput={handleEditorInput}
                  className="editor-content prose max-w-none focus:outline-none text-gray-700"
                  style={{ transform: `scale(${zoom})`, transformOrigin: 'top left', width: `${100 / zoom}%` }}
                  suppressContentEditableWarning={true}
                >
                  <p className="text-gray-400 italic">Select a section to start editing...</p>
                </div>
              ) : (
                <textarea
                  ref={htmlTextareaRef}
                  value={localHtml}
                  onChange={handleHtmlInput}
                  className="w-full h-full font-mono text-sm text-gray-800 bg-gray-50 border border-gray-200 rounded-lg p-4 focus:outline-none focus:ring-2 focus:ring-brand-primary/50 focus:border-brand-primary resize-none"
                  style={{ minHeight: '100%', tabSize: 2 }}
                  spellCheck="false"
                  placeholder="Full XHTML source will appear here..."
                />
              )}
            </div>
          </div>
        </main>
      </div>

      {/* Metadata Modal */}
      <MetadataModal
        isOpen={showMetadata}
        onClose={() => setShowMetadata(false)}
        metadata={metadata}
        onChange={(field: string, value: string) => setMetadata((prev: any) => ({ ...prev, [field]: value }))}
      />
    </div>
  );
}

/* ═══════════════════════════════════════════════════════════════════════════ */
/*  Jobs list                                                                */
/* ═══════════════════════════════════════════════════════════════════════════ */

function EpubJobsList({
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
            <h1>EPUB Conversion Jobs</h1>
            <div className="sub">Track PDF → EPUB conversions, download EPUBs, view S3 links</div>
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
                        <div className="file-icon"><span className="ext">EPUB</span></div>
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
                          <a href={pdfToEpubApi.downloadUrl(job.output_filename)} download className="icon-btn primary" title="Download EPUB"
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
        Showing <strong>{filtered.length}</strong> of {jobs.length} job{jobs.length === 1 ? '' : 's'} ·
        click any row to see full detail · <span className="kbd">Esc</span> to close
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

function EpubJobDrawer({ job, onClose, onDelete, onStop }: { job: StoredJob; onClose: () => void; onDelete: (id: string) => void; onStop: (id: string) => void }) {
  return (
    <>
      <div className="drawer-mask" onClick={onClose} />
      <div className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-head">
          <div className="file-icon"><span className="ext">EPUB</span></div>
          <div className="meta-block">
            <h2>{job.filename}</h2>
            <div className="sub"><span className="mono">{job.job_id}</span> · pdf_to_epub</div>
            <div style={{ marginTop: 10, display: 'flex', gap: 8, alignItems: 'center' }}>
              <span className={`atpdf-status atpdf-status-${job.status}`}>{job.status}</span>
              {job.status === 'completed' && job.output_filename && (
                <a href={pdfToEpubApi.downloadUrl(job.output_filename)} download className="btn btn-primary btn-sm"
                  onClick={e => e.stopPropagation()}>
                  <I.Download /> Download EPUB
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
                {job.output_filename && (
                  <a href={pdfToEpubApi.downloadUrl(job.output_filename)} download className="atpdf-dl-btn atpdf-dl-excel">
                    <I.Download /> Download EPUB
                  </a>
                )}
                {job.s3_url && (
                  <a href={job.s3_url} target="_blank" rel="noopener noreferrer" className="atpdf-dl-btn atpdf-dl-json">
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
                Converting PDF to EPUB — this may take a few minutes…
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

function EpubConvertSettings({ onBack }: { onBack: () => void }) {
  const [yoloStatus, setYoloStatus] = useState<{ loading: boolean; available: boolean; message: string }>({
    loading: true,
    available: false,
    message: 'Checking...',
  });

  useEffect(() => {
    let active = true;
    pdfToEpubApi.health()
      .then(res => {
        if (active) {
          setYoloStatus({
            loading: false,
            available: !!res.yolo_available,
            message: res.yolo_message || (res.yolo_available ? 'Available' : 'Not found'),
          });
        }
      })
      .catch(() => {
        if (active) {
          setYoloStatus({
            loading: false,
            available: false,
            message: 'Failed to query server health',
          });
        }
      });
    return () => { active = false; };
  }, []);

  return (
    <div className="settings-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Settings /></div>
          <div>
            <h1>Settings</h1>
            <div className="sub">Default settings for PDF → EPUB conversions.</div>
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
                <label>AI Section Detection</label>
                <div className="desc">Uses an LLM to intelligently detect chapter boundaries and frontmatter/backmatter. Enabled by default via server configuration.</div>
              </div>
              <span style={{ fontSize: 13, color: 'var(--muted)' }}>Server-configured</span>
            </div>
            <div className="row">
              <div>
                <label>YOLO Layout Detection</label>
                <div className="desc">Uses DocLayout-YOLO to detect headers, footers, and page numbers for clean extraction.</div>
              </div>
              <span style={{ 
                fontSize: 13, 
                color: yoloStatus.loading ? 'var(--muted)' : (yoloStatus.available ? 'var(--green)' : 'var(--red)'),
                fontWeight: yoloStatus.loading ? 'normal' : '600'
              }}>
                {yoloStatus.message}
              </span>
            </div>
            <div className="row">
              <div>
                <label>Language Detection</label>
                <div className="desc">Automatically detects the document language for proper EPUB metadata and dehyphenation.</div>
              </div>
              <span style={{ fontSize: 13, color: 'var(--muted)' }}>Auto-detect</span>
            </div>
            <div className="row" style={{ borderBottom: 'none' }}>
              <div>
                <label>S3 Upload</label>
                <div className="desc">Generated EPUBs are automatically uploaded to S3 when AWS credentials are configured in the environment.</div>
              </div>
              <span style={{ fontSize: 13, color: 'var(--muted)' }}>Environment-based</span>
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

