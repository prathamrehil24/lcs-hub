import { useState, useRef } from 'react';
import { I } from '../components/icons';
import { conversionAPI } from '../services/api';

interface UploadProps {
  onJobCreated: (jobId: string, fileName: string, fileSize: number, sourceType: string) => void;
  onViewExistingJob: (jobId: string) => void;
  onBack: () => void;
}

export function Upload({ onJobCreated, onViewExistingJob, onBack }: UploadProps) {
  const [activeTab, setActiveTab] = useState<'file' | 'url'>('file');
  const [dragging, setDragging] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [cachedJobId, setCachedJobId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // URL state
  const [url, setUrl] = useState('');
  const [urlError, setUrlError] = useState<string | null>(null);
  const [storageState, setStorageState] = useState<Record<string, any> | null>(null);
  const [storageStateFilename, setStorageStateFilename] = useState<string | null>(null);

  function pickFile(f: File) {
    if (!f.name.toLowerCase().endsWith('.xml')) {
      setFileError('Only XML files (.xml) are supported. Please select an XML file.');
      setFile(null);
      return;
    }
    setFileError(null);
    setApiError(null);
    setCachedJobId(null);
    setFile(f);
  }

  function onDrop(e: React.DragEvent) {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (f) pickFile(f);
  }

  async function submit(forceNew = false) {
    if (!file || submitting) return;
    setSubmitting(true);
    setApiError(null);
    setCachedJobId(null);
    try {
      const res = await conversionAPI.convertFile(file, forceNew);
      if (res.cached) {
        setCachedJobId(res.job_id);
      } else {
        onJobCreated(res.job_id, file.name, file.size, 'xml');
      }
    } catch (e: unknown) {
      setApiError(extractErrorMessage(e));
    } finally {
      setSubmitting(false);
    }
  }

  function validateUrl(val: string) {
    if (!val.trim()) {
      return 'URL is required.';
    }
    try {
      const parsed = new URL(val);
      if (!parsed.pathname.includes('/content/')) {
        return 'URL must contain /content/{slug} (e.g. https://codes.iccsafe.org/content/slug)';
      }
    } catch {
      return 'Please enter a valid URL.';
    }
    return null;
  }

  async function submitUrl() {
    const err = validateUrl(url);
    if (err) {
      setUrlError(err);
      return;
    }
    setUrlError(null);
    setSubmitting(true);
    setApiError(null);
    setCachedJobId(null);
    try {
      const res = await conversionAPI.convertUrl(url, false, storageState || undefined);
      if (res.cached) {
        setCachedJobId(res.job_id);
      } else {
        const match = url.match(/\/content\/([^/]+)/);
        const slug = match ? match[1] : 'scraped_book';
        onJobCreated(res.job_id, slug, 0, 'url');
      }
    } catch (e: unknown) {
      setApiError(extractErrorMessage(e));
    } finally {
      setSubmitting(false);
    }
  }

  function handleStorageStateFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    if (!f) return;
    if (!f.name.toLowerCase().endsWith('.json')) {
      alert('Please select a JSON file (.json) for the storage state.');
      return;
    }
    const reader = new FileReader();
    reader.onload = (event) => {
      try {
        const json = JSON.parse(event.target?.result as string);
        setStorageState(json);
        setStorageStateFilename(f.name);
      } catch (err) {
        alert('Invalid JSON file.');
      }
    };
    reader.readAsText(f);
  }

  function formatSize(bytes: number) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
  }

  // ── Already-converted notice ─────────────────────────────────────────────
  if (cachedJobId) {
    return (
      <div className="upload-wrap">
        <div className="page-head">
          <div className="titles">
            <div className="icon-bubble" style={{ background: 'var(--green-50)', color: 'var(--green)' }}>
              <I.Check />
            </div>
            <div>
              <h1>Already converted</h1>
              <div className="sub">This content was previously converted. No cost was incurred.</div>
            </div>
          </div>
          <div className="actions">
            <button className="btn btn-ghost" onClick={onBack}>Cancel</button>
          </div>
        </div>

        <div style={{
          background: 'color-mix(in oklab, var(--green) 8%, var(--surface))',
          border: '1px solid color-mix(in oklab, var(--green) 25%, var(--border))',
          borderRadius: 12,
          padding: '20px 24px',
          display: 'flex',
          flexDirection: 'column',
          gap: 16,
        }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
            <div style={{ color: 'var(--green)', marginTop: 2, flexShrink: 0 }}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
              </svg>
            </div>
            <div>
              <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--text)' }}>
                {activeTab === 'url' ? url : file?.name}
              </div>
              <div style={{ fontSize: 13, color: 'var(--muted)', marginTop: 3 }}>
                {activeTab === 'url' ? 'ICC Publication URL' : (file ? formatSize(file.size) : '')} · Converted from classification cache · $0.00
              </div>
              <div style={{ fontSize: 12, color: 'var(--muted)', marginTop: 2 }}>
                Job ID: <span style={{ fontFamily: 'monospace' }}>{cachedJobId}</span>
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button
              className="btn btn-primary"
              onClick={() => onViewExistingJob(cachedJobId)}
            >
              <I.List /> View job &amp; download
            </button>
            <button
              className="btn btn-secondary"
              onClick={() => activeTab === 'url' ? submitUrl() : submit(true)}
              disabled={submitting}
            >
              {submitting ? 'Starting…' : 'Convert again (fresh)'}
            </button>
            <button className="btn btn-ghost" onClick={onBack}>
              Back
            </button>
          </div>
        </div>

        <div style={{ marginTop: 12, fontSize: 12, color: 'var(--muted)' }}>
          "Convert again" will re-run the full scrape and AI classification pipeline. Use this only if the source content has changed.
        </div>
      </div>
    );
  }

  // ── Normal upload form ────────────────────────────────────────────────────
  return (
    <div className="upload-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Upload /></div>
          <div>
            <h1>Start a new conversion</h1>
            <div className="sub">Choose between uploading an XML file or providing an ICCSafe codes URL to scrape.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Cancel</button>
        </div>
      </div>

      <div className="tabs" style={{ display: 'flex', gap: 16, borderBottom: '1px solid var(--border)', marginBottom: 24, paddingBottom: 8 }}>
        <button
          className={`tab-btn ${activeTab === 'file' ? 'active' : ''}`}
          style={{
            background: 'none',
            border: 'none',
            fontSize: 15,
            fontWeight: 600,
            color: activeTab === 'file' ? 'var(--accent-600)' : 'var(--text-muted)',
            borderBottom: activeTab === 'file' ? '2px solid var(--accent-600)' : '2px solid transparent',
            padding: '8px 16px',
            cursor: 'pointer',
            marginBottom: -10,
          }}
          onClick={() => { setActiveTab('file'); setApiError(null); }}
        >
          📄 XML File
        </button>
        <button
          className={`tab-btn ${activeTab === 'url' ? 'active' : ''}`}
          style={{
            background: 'none',
            border: 'none',
            fontSize: 15,
            fontWeight: 600,
            color: activeTab === 'url' ? 'var(--accent-600)' : 'var(--text-muted)',
            borderBottom: activeTab === 'url' ? '2px solid var(--accent-600)' : '2px solid transparent',
            padding: '8px 16px',
            cursor: 'pointer',
            marginBottom: -10,
          }}
          onClick={() => { setActiveTab('url'); setApiError(null); }}
        >
          🔗 URL
        </button>
      </div>

      {apiError && (
        <div style={{ marginBottom: 16, padding: '10px 14px', borderRadius: 8, background: 'var(--red-50)', color: 'var(--red)', fontSize: 13, border: '1px solid color-mix(in oklab, var(--red) 20%, var(--border))' }}>
          <strong>Conversion failed:</strong> {apiError}
        </div>
      )}

      {activeTab === 'file' ? (
        <>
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
              accept=".xml,application/xml,text/xml"
              style={{ display: 'none' }}
              onChange={(e) => { if (e.target.files?.[0]) pickFile(e.target.files[0]); }}
            />
            <div className="dz-icon"><I.Upload /></div>

            {!file ? (
              <>
                <h3>Drop an XML file here, or click to browse</h3>
                <p>ICC XML v1 documents only · up to 200 MB</p>
                {fileError && (
                  <p style={{ color: 'var(--red)', fontWeight: 600, marginTop: 8 }}>{fileError}</p>
                )}
                <div className="formats">
                  <span className="fmt-pill">XML</span>
                </div>
              </>
            ) : (
              <>
                <h3 style={{ color: 'var(--accent-600)' }}>{file.name}</h3>
                <p>{formatSize(file.size)} · XML · ready to convert</p>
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

          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 20 }}>
            <button className="btn btn-secondary" onClick={onBack}>Back</button>
            <button
              className="btn btn-primary btn-lg"
              onClick={() => submit(false)}
              disabled={!file || submitting}
              style={{ opacity: file ? 1 : 0.5 }}
            >
              {submitting ? (
                <>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ animation: 'spin 0.8s linear infinite' }}>
                    <path d="M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" opacity="0.25"/><path d="M21 12a9 9 0 0 1-9 9" strokeLinecap="round"/>
                  </svg>
                  Uploading…
                </>
              ) : (
                <><I.PlaySm /> Start conversion</>
              )}
            </button>
          </div>
        </>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
          <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <label htmlFor="content-url" style={{ fontWeight: 600, fontSize: 14 }}>
              ICC Content Page URL
            </label>
            <input
              id="content-url"
              type="text"
              placeholder="https://codes.iccsafe.org/content/IBC2024P1"
              value={url}
              onChange={(e) => {
                setUrl(e.target.value);
                if (urlError) setUrlError(null);
              }}
              className="input"
              style={{
                width: '100%',
                padding: '12px 14px',
                borderRadius: 8,
                border: '1px solid var(--border)',
                background: 'var(--surface)',
                color: 'var(--text)',
                fontSize: 14,
              }}
            />
            {urlError && (
              <span style={{ color: 'var(--red)', fontSize: 12.5, fontWeight: 500 }}>
                {urlError}
              </span>
            )}
            <p style={{ margin: 0, fontSize: 12.5, color: 'var(--text-muted)' }}>
              Provide the canonical URL of the ICC publication content page. The system will auto-discover the book ID and scrape its chapters.
            </p>
          </div>

          <div className="form-group" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <label style={{ fontWeight: 600, fontSize: 14, display: 'flex', alignItems: 'center', gap: 6 }}>
              Authentication State JSON <span style={{ fontWeight: 'normal', fontSize: 12, color: 'var(--text-muted)' }}>(Optional)</span>
            </label>
            <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
              <input
                id="storage-state"
                type="file"
                accept=".json"
                style={{ display: 'none' }}
                onChange={handleStorageStateFileChange}
              />
              <button
                type="button"
                className="btn btn-secondary btn-sm"
                onClick={() => document.getElementById('storage-state')?.click()}
              >
                <I.Upload /> Select storage_state.json
              </button>
              {storageStateFilename ? (
                <span style={{ fontSize: 13, color: 'var(--green)', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <I.Check /> {storageStateFilename}
                  <button
                    type="button"
                    style={{ background: 'none', border: 'none', color: 'var(--red)', cursor: 'pointer', padding: 0, marginLeft: 4 }}
                    onClick={() => { setStorageState(null); setStorageStateFilename(null); }}
                    title="Remove"
                  >
                    <I.X />
                  </button>
                </span>
              ) : (
                <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                  No file selected (public scraping only)
                </span>
              )}
            </div>
            <p style={{ margin: 0, fontSize: 12.5, color: 'var(--text-muted)' }}>
              Provide a Playwright <code>storageState.json</code> file if you need to scrape private/authenticated chapters.
            </p>
          </div>

          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end', marginTop: 10 }}>
            <button className="btn btn-secondary" onClick={onBack}>Back</button>
            <button
              className="btn btn-primary btn-lg"
              onClick={submitUrl}
              disabled={submitting}
            >
              {submitting ? (
                <>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" style={{ animation: 'spin 0.8s linear infinite' }}>
                    <path d="M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" opacity="0.25"/><path d="M21 12a9 9 0 0 1-9 9" strokeLinecap="round"/>
                  </svg>
                  Initializing Scraper…
                </>
              ) : (
                <><I.PlaySm /> Start scrape &amp; convert</>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function extractErrorMessage(e: unknown): string {
  if (typeof e === 'object' && e !== null) {
    const err = e as Record<string, unknown>;
    if (err.response && typeof err.response === 'object') {
      const resp = err.response as Record<string, unknown>;
      if (resp.data && typeof resp.data === 'object') {
        const data = resp.data as Record<string, unknown>;
        if (typeof data.detail === 'string') return data.detail;
      }
      if (typeof resp.status === 'number') return `Server error ${resp.status}`;
    }
    if (typeof err.message === 'string') return err.message;
  }
  return 'Unknown error';
}
