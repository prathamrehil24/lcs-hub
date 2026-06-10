import { I } from './icons';

interface ComingSoonProps {
  moduleName: string;
  description: string;
  icon: React.ReactNode;
  features: string[];
}

export function ComingSoon({ moduleName, description, icon, features }: ComingSoonProps) {
  return (
    <div className="coming-soon-wrap">
      <div className="coming-soon-inner">
        <div className="coming-soon-icon">{icon}</div>
        <h1 className="coming-soon-title">{moduleName}</h1>
        <p className="coming-soon-desc">{description}</p>

        <div className="coming-soon-badge">
          <I.Sparkles /> Coming Soon
        </div>

        <div className="coming-soon-features">
          <div className="csf-title">Planned features</div>
          {features.map((f, i) => (
            <div key={i} className="csf-item">
              <I.Check /> {f}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
