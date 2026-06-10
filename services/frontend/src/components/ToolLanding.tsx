import { I } from './icons';

/**
 * Reusable landing layout used by every tool module (Alt Text PDF / ePUB /
 * PPT and the ICC XML converter).
 *
 * Always renders 4 action cards so every tool feels the same:
 *   1. Start (primary action — upload / new job)
 *   2. Jobs  (list of running + historical jobs)
 *   3. Activity (analytics & live event feed)
 *   4. Settings (model config, retention, etc.)
 *
 * All 4 actions are required so the grid layout stays uniform.
 */
export interface ToolLandingProps {
  /** Tool / product title shown as the H1 (e.g. "Alt Text PDF"). */
  title: string;
  /** One-line description displayed below the title. */
  subtitle: string;

  /** Primary action — usually opens the upload / new-job tab. */
  onStart: () => void;
  /** Opens the jobs list. */
  onJobs: () => void;
  /** Opens the per-tool activity / analytics view. */
  onActivity: () => void;
  /** Opens the per-tool settings / config view. */
  onSettings: () => void;

  /** Labels and badges per card — all optional with sensible defaults. */
  startLabel?: string;
  startDesc?: string;
  startBadges?: string[];

  jobsLabel?: string;
  jobsDesc?: string;
  jobCount?: number;

  activityLabel?: string;
  activityDesc?: string;

  settingsLabel?: string;
  settingsDesc?: string;

  /** Bottom info strip — three short messages explaining the tool. */
  infoItems?: { icon: React.ReactNode; text: string }[];
}

export function ToolLanding({
  title,
  subtitle,
  onStart,
  onJobs,
  onActivity,
  onSettings,
  startLabel = 'Start a new job',
  startDesc = 'Upload a file and queue it for AI processing.',
  startBadges,
  jobsLabel = 'View all jobs',
  jobsDesc = 'Monitor running jobs, download results, retry failures.',
  jobCount = 0,
  activityLabel = 'Activity',
  activityDesc = 'Dashboard for token usage, spend, success rates and the live event feed.',
  settingsLabel = 'Settings',
  settingsDesc = 'Pick the default model, length limits, S3 bucket and other defaults.',
  infoItems,
}: ToolLandingProps) {
  return (
    <div className="landing-v2">
      {/* Page header */}
      <div className="lv2-head">
        <div>
          <h1 className="lv2-title">{title}</h1>
          <p className="lv2-sub">{subtitle}</p>
        </div>
      </div>

      {/* Action cards (always 4 in a 2x2 grid) */}
      <div className="lv2-cards">
        <button className="lv2-card lv2-card-primary" onClick={onStart}>
          <div className="lv2-card-icon accent"><I.Upload /></div>
          <div className="lv2-card-body">
            <div className="lv2-card-title">{startLabel}</div>
            <div className="lv2-card-desc">{startDesc}</div>
            {startBadges && startBadges.length > 0 && (
              <div className="lv2-card-formats">
                {startBadges.map(b => (
                  <span key={b} className="lv2-badge">{b}</span>
                ))}
              </div>
            )}
          </div>
          <div className="lv2-card-arrow"><I.ArrowRight /></div>
        </button>

        <button className="lv2-card" onClick={onJobs}>
          <div className="lv2-card-icon neutral"><I.List /></div>
          <div className="lv2-card-body">
            <div className="lv2-card-title">{jobsLabel}</div>
            <div className="lv2-card-desc">{jobsDesc}</div>
            <div className="lv2-card-formats">
              <span className="lv2-badge neutral">{jobCount} job{jobCount !== 1 ? 's' : ''}</span>
              <span className="lv2-badge neutral">Live updates</span>
            </div>
          </div>
          <div className="lv2-card-arrow"><I.ArrowRight /></div>
        </button>

        <button className="lv2-card" onClick={onActivity}>
          <div className="lv2-card-icon neutral"><I.Activity /></div>
          <div className="lv2-card-body">
            <div className="lv2-card-title">{activityLabel}</div>
            <div className="lv2-card-desc">{activityDesc}</div>
            <div className="lv2-card-formats">
              <span className="lv2-badge neutral">Analytics</span>
              <span className="lv2-badge neutral">Events</span>
            </div>
          </div>
          <div className="lv2-card-arrow"><I.ArrowRight /></div>
        </button>

        <button className="lv2-card" onClick={onSettings}>
          <div className="lv2-card-icon neutral"><I.Settings /></div>
          <div className="lv2-card-body">
            <div className="lv2-card-title">{settingsLabel}</div>
            <div className="lv2-card-desc">{settingsDesc}</div>
            <div className="lv2-card-formats">
              <span className="lv2-badge neutral">Model &amp; cost</span>
              <span className="lv2-badge neutral">Defaults</span>
            </div>
          </div>
          <div className="lv2-card-arrow"><I.ArrowRight /></div>
        </button>
      </div>

      {/* Info strip */}
      {infoItems && infoItems.length > 0 && (
        <div className="lv2-info">
          {infoItems.map((item, i) => (
            <div key={i} className="lv2-info-item">{item.icon} {item.text}</div>
          ))}
        </div>
      )}
    </div>
  );
}
