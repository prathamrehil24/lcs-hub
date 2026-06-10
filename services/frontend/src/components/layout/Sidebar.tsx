import { useAuth } from '../../contexts/AuthContext';
import { useModule } from '../../contexts/ModuleContext';
import { I } from '../icons';
import type { ModuleType } from '../../types/api';

interface ModuleTab {
  key: ModuleType;
  label: string;
  shortLabel: string;
  icon: React.ReactNode;
  description: string;
}

const MODULE_TABS: ModuleTab[] = [
  {
    key: 'alt_text_pdf',
    label: 'Alt Text PDF',
    shortLabel: 'PDF',
    icon: <I.FileText />,
    description: 'Generate alt text for PDF documents',
  },
  {
    key: 'alt_text_epub',
    label: 'Alt Text ePUB',
    shortLabel: 'ePUB',
    icon: <I.Book />,
    description: 'Generate alt text for ePUB publications',
  },
  {
    key: 'alt_text_ppt',
    label: 'Alt Text PPT',
    shortLabel: 'PPT',
    icon: <I.Presentation />,
    description: 'Generate alt text for PowerPoint files',
  },
  {
    key: 'pdf_to_epub',
    label: 'PDF → EPUB',
    shortLabel: 'P→E',
    icon: <I.BookArrow />,
    description: 'Convert PDF documents to accessible EPUB',
  },
  {
    key: 'pdf_to_html',
    label: 'PDF → HTML',
    shortLabel: 'P→H',
    icon: <I.Code />,
    description: 'Convert PDF documents to structured HTML',
  },
  {
    key: 'icc_xml',
    label: 'ICC XML v1→2',
    shortLabel: 'ICC',
    icon: <I.Xml />,
    description: 'ICC XML v1 to v2 conversion',
  },
];

interface SidebarProps {
  expanded: boolean;
  onToggle: () => void;
  onNavigate: (route: string) => void;
  currentRoute: string;
  isAdmin: boolean;
  isSuperAdmin: boolean;
}

export function Sidebar({ expanded, onToggle, onNavigate, currentRoute, isAdmin, isSuperAdmin: _isSuperAdmin }: SidebarProps) {
  const { canAccessModule } = useAuth();
  const { activeModule, setActiveModule } = useModule();

  function handleModuleClick(mod: ModuleType) {
    if (!canAccessModule(mod)) return;
    setActiveModule(mod);
    onNavigate('landing');
  }

  return (
    <aside className={`lcs-sidebar ${expanded ? 'expanded' : ''}`}>
      {/* Collapse toggle */}
      <button className="sidebar-toggle" onClick={onToggle} aria-label="Toggle sidebar">
        <I.Menu />
      </button>

      {/* Module navigation */}
      <nav className="sidebar-modules" aria-label="LCS Hub modules">
        <div className="sidebar-section-label">{expanded ? 'Modules' : ''}</div>
        {MODULE_TABS.map(tab => {
          const accessible = canAccessModule(tab.key);
          const active = activeModule === tab.key && (currentRoute === 'landing' || currentRoute === 'upload' || currentRoute === 'list' || currentRoute === 'activity' || currentRoute === 'settings');
          return (
            <button
              key={tab.key}
              className={`sidebar-module-btn ${active ? 'active' : ''} ${!accessible ? 'locked' : ''}`}
              onClick={() => handleModuleClick(tab.key)}
              title={expanded ? tab.description : tab.label}
              disabled={!accessible}
              aria-current={active ? 'page' : undefined}
            >
              <span className="sidebar-module-icon">{tab.icon}</span>
              {expanded && (
                <span className="sidebar-module-label">{tab.label}</span>
              )}
              {!accessible && <span className="sidebar-lock"><I.Lock /></span>}
            </button>
          );
        })}
      </nav>



      {/* Admin navigation — only Users is truly global */}
      {isAdmin && (
        <nav className="sidebar-admin" aria-label="Admin">
          <div className="sidebar-sep" />
          <div className="sidebar-section-label">{expanded ? 'Admin' : ''}</div>
          <button
            className={`sidebar-nav-btn ${currentRoute === 'users' ? 'active' : ''}`}
            onClick={() => onNavigate('users')}
            title={expanded ? 'Users' : 'Users'}
          >
            <I.Users />
            {expanded && <span>Users</span>}
          </button>
        </nav>
      )}
    </aside>
  );
}
