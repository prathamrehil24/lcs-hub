import { useState } from 'react';
import { I } from '../components/icons';
import type { AppSettings } from '../types/api';
import { ICC_MODELS as MODELS, formatModelOption } from '../utils/models';

interface SettingsProps {
  settings: AppSettings;
  onChange: (s: AppSettings) => void;
  onBack: () => void;
}

export function Settings({ settings, onChange, onBack }: SettingsProps) {
  const [draft, setDraft] = useState<AppSettings>(settings);
  const [saved, setSaved] = useState(false);

  function set<K extends keyof AppSettings>(k: K, v: AppSettings[K]) {
    setDraft(d => ({ ...d, [k]: v }));
    setSaved(false);
  }

  function save() {
    onChange(draft);
    setSaved(true);
    setTimeout(() => setSaved(false), 2200);
  }

  const dirty = JSON.stringify(draft) !== JSON.stringify(settings);

  return (
    <div className="settings-wrap">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.Settings /></div>
          <div>
            <h1>Settings</h1>
            <div className="sub">Defaults applied to every new conversion. Change anytime.</div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-ghost" onClick={onBack}>Back</button>
          <button className="btn btn-primary" onClick={save} disabled={!dirty} style={{ opacity: dirty ? 1 : 0.5 }}>
            {saved ? <><I.Check /> Saved</> : 'Save changes'}
          </button>
        </div>
      </div>

      <div className="settings-grid">
        <aside className="settings-nav">
          <a href="#conversion" className="active">Conversion defaults</a>
          <a href="#notifications">Notifications</a>
          <a href="#data">Data &amp; retention</a>
        </aside>

        <div className="settings-content">
          <section id="conversion" className="config-panel">
            <div className="section-title">Conversion defaults</div>
            <div className="row">
              <div>
                <label>Model</label>
                <div className="desc">Used for stages 3–5 (classify, transform, enrich).</div>
              </div>
              <select value={draft.defaultModel} onChange={(e) => set('defaultModel', e.target.value)}>
                {MODELS.map(m => (
                  <option key={m.id} value={m.id}>{formatModelOption(m)}</option>
                ))}
              </select>
            </div>
            <div className="row">
              <div>
                <label>Validation mode</label>
                <div className="desc">How strict the final ICC v2 XSD check should be.</div>
              </div>
              <div className="toggle-pills">
                {(['strict', 'lenient', 'skip'] as const).map(v => (
                  <button key={v} className={`tp ${draft.validation === v ? 'active' : ''}`} onClick={() => set('validation', v)}>
                    {v.charAt(0).toUpperCase() + v.slice(1)}
                  </button>
                ))}
              </div>
            </div>
            <div className="row">
              <div>
                <label>Priority</label>
                <div className="desc">Higher priority jobs run before queued ones.</div>
              </div>
              <div className="toggle-pills">
                {(['low', 'normal', 'high'] as const).map(v => (
                  <button key={v} className={`tp ${draft.priority === v ? 'active' : ''}`} onClick={() => set('priority', v)}>
                    {v.charAt(0).toUpperCase() + v.slice(1)}
                  </button>
                ))}
              </div>
            </div>
            <div className="row">
              <div>
                <label>Auto-retry on failure</label>
                <div className="desc">Retry transient errors up to 3 times before giving up.</div>
              </div>
              <div className="toggle-pills">
                <button className={`tp ${draft.autoRetry ? 'active' : ''}`} onClick={() => set('autoRetry', true)}>On</button>
                <button className={`tp ${!draft.autoRetry ? 'active' : ''}`} onClick={() => set('autoRetry', false)}>Off</button>
              </div>
            </div>
          </section>

          <section id="notifications" className="config-panel">
            <div className="section-title">Notifications</div>
            <div className="row">
              <div>
                <label>Email when a job fails</label>
                <div className="desc">Get notified when a conversion fails.</div>
              </div>
              <div className="toggle-pills">
                <button className={`tp ${draft.emailOnFail ? 'active' : ''}`} onClick={() => set('emailOnFail', true)}>On</button>
                <button className={`tp ${!draft.emailOnFail ? 'active' : ''}`} onClick={() => set('emailOnFail', false)}>Off</button>
              </div>
            </div>
            <div className="row">
              <div>
                <label>Email when a job completes</label>
                <div className="desc">Receive download link for finished ICC v2 XML.</div>
              </div>
              <div className="toggle-pills">
                <button className={`tp ${draft.emailOnComplete ? 'active' : ''}`} onClick={() => set('emailOnComplete', true)}>On</button>
                <button className={`tp ${!draft.emailOnComplete ? 'active' : ''}`} onClick={() => set('emailOnComplete', false)}>Off</button>
              </div>
            </div>
          </section>

          <section id="data" className="config-panel">
            <div className="section-title">Data &amp; retention</div>
            <div className="row">
              <div>
                <label>Keep generated XML for</label>
                <div className="desc">After this many days, output files are purged. Job records remain.</div>
              </div>
              <select value={draft.retentionDays} onChange={(e) => set('retentionDays', Number(e.target.value))}>
                <option value={7}>7 days</option>
                <option value={30}>30 days</option>
                <option value={90}>90 days</option>
                <option value={365}>1 year</option>
              </select>
            </div>
          </section>

        </div>
      </div>
    </div>
  );
}
