import { useState } from 'react';
import { I } from '../icons';
import { useAuth } from '../../contexts/AuthContext';
import { useModule } from '../../contexts/ModuleContext';
import { MODULE_LABELS } from '../../types/api';

interface HeaderProps {
  onNavigate: (route: string) => void;
  onLogout: () => void;
}

export function Header({ onNavigate, onLogout }: HeaderProps) {
  const { user, isAdmin, isSuperAdmin } = useAuth();
  const { activeModule } = useModule();
  const [menuOpen, setMenuOpen] = useState(false);

  function handleLogout() {
    setMenuOpen(false);
    onLogout();
  }

  function roleBadge() {
    if (isSuperAdmin) return 'Super Admin';
    if (isAdmin) return 'Admin';
    return 'User';
  }

  return (
    <header className="lcs-header">
      {/* Brand */}
      <div className="lcs-brand" onClick={() => onNavigate('landing')}>
        <img src="/logo.svg" alt="LCS Hub" className="lcs-logo" />
        <div className="lcs-brand-text">
          <span className="lcs-brand-name">LCS Hub</span>
          <span className="lcs-brand-module">{MODULE_LABELS[activeModule]}</span>
        </div>
      </div>

      {/* Spacer */}
      <div className="lcs-header-spacer" />

      {/* User menu */}
      <div className="user-menu-wrap">
        <button
          className={`user-chip ${menuOpen ? 'open' : ''}`}
          onClick={() => setMenuOpen(o => !o)}
          aria-haspopup="menu"
          aria-expanded={menuOpen}
        >
          <span className="avatar">{user?.username?.[0]?.toUpperCase() ?? 'U'}</span>
          <div className="user-chip-info">
            <span className="user-chip-name">{user?.username ?? 'User'}</span>
            <span className="user-chip-role">{roleBadge()}</span>
          </div>
          <I.Chevron />
        </button>

        {menuOpen && (
          <div className="user-menu" role="menu" onClick={() => setMenuOpen(false)}>
            <div className="um-head">
              <span className="avatar lg">{user?.username?.[0]?.toUpperCase() ?? 'U'}</span>
              <div>
                <div className="um-name">{user?.username}</div>
                <div className="um-email">{user?.email || roleBadge()}</div>
              </div>
            </div>
            <div className="um-sep" />
            {(isAdmin || isSuperAdmin) && (
              <>
                <button className="um-item" onClick={() => onNavigate('users')} role="menuitem">
                  <I.Users /> User management
                </button>
                <div className="um-sep" />
              </>
            )}
            <button className="um-item danger" onClick={handleLogout} role="menuitem">
              <I.Logout /> Sign out
            </button>
          </div>
        )}
      </div>
    </header>
  );
}
