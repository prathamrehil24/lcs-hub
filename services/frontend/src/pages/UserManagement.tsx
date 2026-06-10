import { useState, useEffect, useCallback, useMemo } from 'react';
import { I } from '../components/icons';
import { conversionAPI } from '../services/api';
import { useAuth } from '../contexts/AuthContext';
import type { AuthUser, UserStats, ModuleType } from '../types/api';
import { MODULE_LABELS, ALL_MODULES } from '../types/api';
import { formatRelative, formatCost } from '../utils/format';

interface UserManagementProps {
  onBack: () => void;
}

function roleBadgeClass(role: string) {
  if (role === 'super_admin') return 'running';
  if (role === 'admin') return 'queued';
  return 'done';
}

function roleLabel(role: string) {
  if (role === 'super_admin') return 'Super Admin';
  if (role === 'admin') return 'Admin';
  return 'User';
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export function UserManagement({ onBack }: UserManagementProps) {
  const { user: me, isSuperAdmin } = useAuth();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [showCreate, setShowCreate] = useState(false);
  const [editUser, setEditUser] = useState<AuthUser | null>(null);

  // Navigation state: which "detail" view is open
  // 'admin-detail' = viewing an admin's detail page (super_admin only)
  // 'user-dashboard' = viewing a user's dashboard
  const [detailView, setDetailView] = useState<'admin-detail' | 'user-dashboard' | null>(null);
  const [selectedAdmin, setSelectedAdmin] = useState<AuthUser | null>(null);
  const [selectedUser, setSelectedUser] = useState<AuthUser | null>(null);

  const [toast, setToast] = useState('');

  function pushToast(msg: string) {
    setToast(msg);
    setTimeout(() => setToast(''), 3000);
  }

  const load = useCallback(async () => {
    try {
      setLoading(true);
      setUsers(await conversionAPI.listUsers());
    } catch { pushToast('Failed to load users'); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Number of managed users per admin id
  const managedCountMap = useMemo(() => {
    const map: Record<number, number> = {};
    users.forEach(u => {
      if (u.created_by_id != null) {
        map[u.created_by_id] = (map[u.created_by_id] ?? 0) + 1;
      }
    });
    return map;
  }, [users]);

  async function handleToggleActive(u: AuthUser) {
    try {
      await conversionAPI.updateUser(u.id, { is_active: !u.is_active });
      pushToast(`User ${u.username} ${u.is_active ? 'disabled' : 'enabled'}`);
      load();
    } catch { pushToast('Update failed'); }
  }

  async function handleChangeRole(u: AuthUser) {
    const newRole = u.role === 'admin' ? 'user' : 'admin';
    try {
      await conversionAPI.updateUser(u.id, { role: newRole });
      pushToast(`${u.username} is now ${newRole}`);
      load();
    } catch { pushToast('Update failed'); }
  }

  function openRow(u: AuthUser) {
    if (isSuperAdmin && u.role === 'admin') {
      setSelectedAdmin(u);
      setDetailView('admin-detail');
    } else {
      setSelectedUser(u);
      setDetailView('user-dashboard');
    }
  }

  // ---- Admin detail page ----
  if (detailView === 'admin-detail' && selectedAdmin) {
    const adminUsers = users.filter(u => u.created_by_id === selectedAdmin.id);
    return (
      <>
        <AdminDetailPage
          admin={selectedAdmin}
          managedUsers={adminUsers}
          onBack={() => { setDetailView(null); setSelectedAdmin(null); load(); }}
          onEditAdmin={() => setEditUser(selectedAdmin)}
          onOpenUser={u => { setSelectedUser(u); setDetailView('user-dashboard'); }}
          pushToast={pushToast}
        />
        {editUser && (
          <EditUserModal
            user={editUser}
            isSuperAdmin={isSuperAdmin}
            onClose={() => setEditUser(null)}
            onSaved={async () => {
              setEditUser(null);
              const fresh = await conversionAPI.listUsers();
              setUsers(fresh);
              const updated = fresh.find(u => u.id === selectedAdmin.id);
              if (updated) setSelectedAdmin(updated);
              pushToast('User updated');
            }}
          />
        )}
        {toast && <div className="toast-stack"><div className="toast success">{toast}</div></div>}
      </>
    );
  }

  // ---- User dashboard ----
  if (detailView === 'user-dashboard' && selectedUser) {
    return (
      <>
        <UserDashboard
          user={selectedUser}
          onBack={() => {
            // If came from admin detail, go back there
            if (selectedAdmin && selectedUser.created_by_id === selectedAdmin.id) {
              setDetailView('admin-detail');
            } else {
              setDetailView(null);
            }
            setSelectedUser(null);
            load();
          }}
          onEdit={() => setEditUser(selectedUser)}
          pushToast={pushToast}
          isSuperAdmin={isSuperAdmin}
        />
        {editUser && (
          <EditUserModal
            user={editUser}
            isSuperAdmin={isSuperAdmin}
            onClose={() => setEditUser(null)}
            onSaved={async () => {
              setEditUser(null);
              const fresh = await conversionAPI.listUsers();
              setUsers(fresh);
              const updated = fresh.find(u => u.id === selectedUser.id);
              if (updated) setSelectedUser(updated);
              pushToast('User updated');
            }}
          />
        )}
        {toast && <div className="toast-stack"><div className="toast success">{toast}</div></div>}
      </>
    );
  }

  // ---- Main list ----
  // Super admin sees only users/admins they directly created; sub-users of other
  // admins are only visible inside that admin's detail page.
  const mainList    = isSuperAdmin ? users.filter(u => u.created_by_id === me?.id) : users;
  const totalUsers  = mainList.length;
  const activeUsers = mainList.filter(u => u.is_active).length;
  const adminCount  = mainList.filter(u => u.role === 'admin').length;

  return (
    <div className="um-page">
      <div className="page-head">
        <div className="titles">
          <div className="icon-bubble"><I.User /></div>
          <div>
            <h1>User Management</h1>
            <div className="sub">
              {isSuperAdmin
                ? 'Manage admins and their users'
                : 'Manage your users and set spend limits'}
            </div>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onBack}>Back</button>
          <button className="btn btn-primary" onClick={() => setShowCreate(true)}>
            <I.Plus /> {isSuperAdmin ? 'Add admin / user' : 'Add user'}
          </button>
        </div>
      </div>

      {/* Summary strip */}
      <div className="um-summary">
        <div className="um-stat">
          <div className="um-stat-val">{totalUsers}</div>
          <div className="um-stat-label">Total</div>
        </div>
        <div className="um-stat">
          <div className="um-stat-val" style={{ color: 'var(--green)' }}>{activeUsers}</div>
          <div className="um-stat-label">Active</div>
        </div>
        <div className="um-stat">
          <div className="um-stat-val" style={{ color: 'var(--muted)' }}>{totalUsers - activeUsers}</div>
          <div className="um-stat-label">Disabled</div>
        </div>
        {isSuperAdmin && (
          <div className="um-stat">
            <div className="um-stat-val">{adminCount}</div>
            <div className="um-stat-label">Admins</div>
          </div>
        )}
      </div>

      <div className="table-card">
        {loading ? (
          <div style={{ padding: '24px', color: 'var(--muted)', fontSize: 13 }}>Loading…</div>
        ) : (
          <div className="table-wrap">
            <table className="jobs">
              <thead>
                <tr>
                  <th>User</th>
                  <th>Role</th>
                  <th>Status</th>
                  <th>Modules</th>
                  {isSuperAdmin && <th>Spend limit</th>}
                  {isSuperAdmin && <th>Users</th>}
                  <th>Created</th>
                  <th style={{ textAlign: 'right', width: 180 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {mainList.map(u => (
                  <tr key={u.id} onClick={() => openRow(u)} style={{ cursor: 'pointer' }}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="avatar" style={{ width: 30, height: 30, fontSize: 12, flexShrink: 0 }}>
                          {u.username[0].toUpperCase()}
                        </span>
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 13, display: 'flex', alignItems: 'center', gap: 6 }}>
                            {u.username}
                            {u.id === me?.id && <span className="lv2-badge" style={{ fontSize: 10 }}>You</span>}
                          </div>
                          <div style={{ fontSize: 11.5, color: 'var(--muted-2)' }}>{u.email || '—'}</div>
                        </div>
                      </div>
                    </td>
                    <td>
                      <span className={`status-badge ${roleBadgeClass(u.role)}`}>{roleLabel(u.role)}</span>
                    </td>
                    <td>
                      <span className={`status-badge ${u.is_active ? 'done' : 'failed'}`}>
                        {u.is_active ? 'Active' : 'Disabled'}
                      </span>
                    </td>
                    <td>
                      {u.role === 'super_admin' ? (
                        <span style={{ fontSize: 11, color: 'var(--accent-600)', fontWeight: 600 }}>All modules</span>
                      ) : (u.module_access ?? []).length === 0 ? (
                        <span style={{ color: 'var(--muted-2)', fontSize: 12 }}>None</span>
                      ) : (
                        <div style={{ display: 'flex', gap: 3, flexWrap: 'wrap' }}>
                          {(u.module_access ?? []).map(m => (
                            <span key={m} className="lv2-badge" style={{ fontSize: 10, padding: '1px 6px' }}>
                              {MODULE_LABELS[m as ModuleType]?.replace('Alt Text ', '').replace('CCC ', '')}
                            </span>
                          ))}
                        </div>
                      )}
                    </td>
                    {isSuperAdmin && (
                      <td style={{ fontSize: 13, color: u.spend_limit_usd && u.role !== 'user' ? 'var(--ink)' : 'var(--muted-2)' }}>
                        {u.role === 'user'
                          ? '—'
                          : u.spend_limit_usd ? `$${u.spend_limit_usd.toFixed(2)}` : 'No limit'}
                      </td>
                    )}
                    {isSuperAdmin && (
                      <td>
                        {u.role === 'admin' ? (
                          <span style={{
                            fontSize: 12, fontWeight: 600,
                            color: managedCountMap[u.id] ? 'var(--accent-600)' : 'var(--muted-2)',
                          }}>
                            {managedCountMap[u.id] ?? 0} user{(managedCountMap[u.id] ?? 0) !== 1 ? 's' : ''}
                          </span>
                        ) : (
                          <span style={{ color: 'var(--muted-2)', fontSize: 12 }}>—</span>
                        )}
                      </td>
                    )}
                    <td style={{ color: 'var(--muted)', fontSize: 13 }}>
                      {formatRelative(new Date(u.created_at).getTime())}
                    </td>
                    <td onClick={e => e.stopPropagation()}>
                      <div className="actions-cell">
                        <button className="btn btn-secondary" style={{ fontSize: 11, padding: '4px 10px', height: 28 }}
                          onClick={() => openRow(u)}>
                          {isSuperAdmin && u.role === 'admin' ? 'Details' : 'Dashboard'}
                        </button>
                        <button className="icon-btn" title="Edit" onClick={() => setEditUser(u)}><I.Settings /></button>
                        {u.id !== me?.id && u.role !== 'super_admin' && (
                          <>
                            {isSuperAdmin && (
                              <button className="icon-btn"
                                title={u.role === 'admin' ? 'Demote to user' : 'Promote to admin'}
                                onClick={() => handleChangeRole(u)}>
                                <I.User />
                              </button>
                            )}
                            <button className={`icon-btn ${u.is_active ? 'danger' : 'primary'}`}
                              title={u.is_active ? 'Disable' : 'Enable'}
                              onClick={() => handleToggleActive(u)}>
                              {u.is_active ? <I.Stop /> : <I.Play />}
                            </button>
                          </>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {showCreate && (
        <CreateUserModal
          isSuperAdmin={isSuperAdmin}
          onClose={() => setShowCreate(false)}
          onCreated={() => { setShowCreate(false); load(); pushToast('User created'); }}
        />
      )}
      {editUser && (
        <EditUserModal
          user={editUser}
          isSuperAdmin={isSuperAdmin}
          onClose={() => setEditUser(null)}
          onSaved={() => { setEditUser(null); load(); pushToast('User updated'); }}
        />
      )}

      {toast && <div className="toast-stack"><div className="toast success">{toast}</div></div>}
    </div>
  );
}


// ---------------------------------------------------------------------------
// Admin detail page — shows admin stats + list of their managed users
// ---------------------------------------------------------------------------

function AdminDetailPage({ admin, managedUsers, onBack, onEditAdmin, onOpenUser, pushToast }: {
  admin: AuthUser;
  managedUsers: AuthUser[];
  onBack: () => void;
  onEditAdmin: () => void;
  onOpenUser: (u: AuthUser) => void;
  pushToast: (msg: string) => void;
}) {
  const [stats, setStats] = useState<UserStats | null>(null);
  const [loadingStats, setLoadingStats] = useState(true);

  useEffect(() => {
    conversionAPI.getUserStats(admin.id)
      .then(setStats)
      .catch(() => pushToast('Failed to load stats'))
      .finally(() => setLoadingStats(false));
  }, [admin.id]);

  const activeManaged  = managedUsers.filter(u => u.is_active).length;

  return (
    <div className="ud-page">
      {/* Header */}
      <div className="page-head">
        <div className="titles">
          <button className="icon-btn" onClick={onBack} title="Back to users">
            <I.ArrowRight style={{ transform: 'rotate(180deg)' }} />
          </button>
          <div className="ud-user-chip">
            <span className="avatar" style={{ width: 36, height: 36, fontSize: 15 }}>
              {admin.username[0].toUpperCase()}
            </span>
            <div>
              <div style={{ fontWeight: 700, fontSize: 16 }}>{admin.username}</div>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>{admin.email || 'Administrator'}</div>
            </div>
            <span className="status-badge queued" style={{ alignSelf: 'center' }}>Admin</span>
            <span className={`status-badge ${admin.is_active ? 'done' : 'failed'}`} style={{ alignSelf: 'center' }}>
              {admin.is_active ? 'Active' : 'Disabled'}
            </span>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onEditAdmin}><I.Settings /> Edit admin</button>
        </div>
      </div>

      {/* Admin job stats */}
      {!loadingStats && stats && (
        <div className="ud-stats" style={{ marginBottom: 24 }}>
          <div className="ud-stat-card">
            <div className="ud-stat-icon" style={{ background: 'var(--accent-50)', color: 'var(--accent-600)' }}><I.List /></div>
            <div><div className="ud-stat-val">{stats.total_jobs}</div><div className="ud-stat-label">Total jobs</div></div>
          </div>
          <div className="ud-stat-card">
            <div className="ud-stat-icon" style={{ background: 'var(--green-50)', color: 'var(--green)' }}><I.Check /></div>
            <div><div className="ud-stat-val" style={{ color: 'var(--green)' }}>{stats.completed_jobs}</div><div className="ud-stat-label">Completed</div></div>
          </div>
          <div className="ud-stat-card">
            <div className="ud-stat-icon" style={{ background: 'var(--amber-50)', color: 'var(--amber)' }}><I.Activity /></div>
            <div><div className="ud-stat-val">{stats.total_tokens.toLocaleString('en-US')}</div><div className="ud-stat-label">Total tokens</div></div>
          </div>
          <div className="ud-stat-card">
            <div className="ud-stat-icon" style={{ background: 'var(--green-50)', color: 'var(--green)' }}><I.Sparkles /></div>
            <div><div className="ud-stat-val">{formatCost(stats.total_spend_usd)}</div><div className="ud-stat-label">Total spend</div></div>
          </div>
          <div className="ud-stat-card">
            <div className="ud-stat-icon" style={{ background: 'var(--accent-50)', color: 'var(--accent-600)' }}><I.User /></div>
            <div><div className="ud-stat-val">{managedUsers.length}</div><div className="ud-stat-label">Managed users</div></div>
          </div>
          <div className="ud-stat-card">
            <div className="ud-stat-icon" style={{ background: 'var(--green-50)', color: 'var(--green)' }}><I.Check /></div>
            <div><div className="ud-stat-val" style={{ color: 'var(--green)' }}>{activeManaged}</div><div className="ud-stat-label">Active users</div></div>
          </div>
        </div>
      )}

      {/* Managed users table */}
      <div style={{ marginBottom: 12 }}>
        <h3 style={{ fontSize: 15, fontWeight: 700, margin: 0 }}>
          Users managed by {admin.username}
          <span style={{ fontWeight: 400, color: 'var(--muted)', fontSize: 13, marginLeft: 8 }}>
            ({managedUsers.length})
          </span>
        </h3>
      </div>

      <div className="table-card">
        {managedUsers.length === 0 ? (
          <div style={{ padding: '32px 24px', textAlign: 'center', color: 'var(--muted)', fontSize: 13 }}>
            No users created by this admin yet.
          </div>
        ) : (
          <div className="table-wrap">
            <table className="jobs">
              <thead>
                <tr>
                  <th>User</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th style={{ textAlign: 'right', width: 120 }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {managedUsers.map(u => (
                  <tr key={u.id} onClick={() => onOpenUser(u)} style={{ cursor: 'pointer' }}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="avatar" style={{ width: 28, height: 28, fontSize: 11, flexShrink: 0 }}>
                          {u.username[0].toUpperCase()}
                        </span>
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 13 }}>{u.username}</div>
                          <div style={{ fontSize: 11.5, color: 'var(--muted-2)' }}>{u.email || '—'}</div>
                        </div>
                      </div>
                    </td>
                    <td>
                      <span className={`status-badge ${u.is_active ? 'done' : 'failed'}`}>
                        {u.is_active ? 'Active' : 'Disabled'}
                      </span>
                    </td>
                    <td style={{ color: 'var(--muted)', fontSize: 13 }}>
                      {formatRelative(new Date(u.created_at).getTime())}
                    </td>
                    <td onClick={e => e.stopPropagation()}>
                      <div className="actions-cell">
                        <button
                          className="btn btn-secondary"
                          style={{ fontSize: 11, padding: '4px 10px', height: 28 }}
                          onClick={() => onOpenUser(u)}
                        >
                          Dashboard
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
    </div>
  );
}


// ---------------------------------------------------------------------------
// Per-user full dashboard
// ---------------------------------------------------------------------------

function UserDashboard({ user, onBack, onEdit, pushToast, isSuperAdmin }: {
  user: AuthUser;
  onBack: () => void;
  onEdit: () => void;
  pushToast: (msg: string) => void;
  isSuperAdmin: boolean;
}) {
  const [stats, setStats] = useState<UserStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [limitInput, setLimitInput] = useState(user.spend_limit_usd?.toString() ?? '');
  const [savingLimit, setSavingLimit] = useState(false);

  useEffect(() => {
    conversionAPI.getUserStats(user.id)
      .then(setStats)
      .catch(() => pushToast('Failed to load stats'))
      .finally(() => setLoading(false));
  }, [user.id]);

  async function saveLimit() {
    const val = parseFloat(limitInput);
    setSavingLimit(true);
    try {
      await conversionAPI.updateUser(user.id, { spend_limit_usd: isNaN(val) || val <= 0 ? 0 : val });
      const fresh = await conversionAPI.getUserStats(user.id);
      setStats(fresh);
      pushToast('Spend limit updated');
    } catch { pushToast('Failed to update limit'); }
    finally { setSavingLimit(false); }
  }

  const spend     = stats?.total_spend_usd ?? 0;
  const limit     = stats?.spend_limit_usd ?? null;
  const limitPct  = limit ? Math.min(100, (spend / limit) * 100) : 0;
  const overLimit = limit ? spend >= limit : false;

  return (
    <div className="ud-page">
      <div className="page-head">
        <div className="titles">
          <button className="icon-btn" onClick={onBack} title="Back"><I.ArrowRight style={{ transform: 'rotate(180deg)' }} /></button>
          <div className="ud-user-chip">
            <span className="avatar" style={{ width: 36, height: 36, fontSize: 15 }}>
              {user.username[0].toUpperCase()}
            </span>
            <div>
              <div style={{ fontWeight: 700, fontSize: 16 }}>{user.username}</div>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>
                {user.email || roleLabel(user.role)}
              </div>
            </div>
            <span className={`status-badge ${roleBadgeClass(user.role)}`} style={{ alignSelf: 'center' }}>
              {roleLabel(user.role)}
            </span>
            <span className={`status-badge ${user.is_active ? 'done' : 'failed'}`} style={{ alignSelf: 'center' }}>
              {user.is_active ? 'Active' : 'Disabled'}
            </span>
          </div>
        </div>
        <div className="actions">
          <button className="btn btn-secondary" onClick={onEdit}><I.Settings /> Edit user</button>
        </div>
      </div>

      {loading ? (
        <div style={{ color: 'var(--muted)', fontSize: 13, padding: '20px 0' }}>Loading stats…</div>
      ) : stats && (
        <>
          <div className="ud-stats">
            <div className="ud-stat-card">
              <div className="ud-stat-icon" style={{ background: 'var(--accent-50)', color: 'var(--accent-600)' }}><I.List /></div>
              <div><div className="ud-stat-val">{stats.total_jobs}</div><div className="ud-stat-label">Total jobs</div></div>
            </div>
            <div className="ud-stat-card">
              <div className="ud-stat-icon" style={{ background: 'var(--green-50)', color: 'var(--green)' }}><I.Check /></div>
              <div><div className="ud-stat-val" style={{ color: 'var(--green)' }}>{stats.completed_jobs}</div><div className="ud-stat-label">Completed</div></div>
            </div>
            <div className="ud-stat-card">
              <div className="ud-stat-icon" style={{ background: 'var(--red-50)', color: 'var(--red)' }}><I.X /></div>
              <div><div className="ud-stat-val" style={{ color: 'var(--red)' }}>{stats.failed_jobs}</div><div className="ud-stat-label">Failed</div></div>
            </div>
            <div className="ud-stat-card">
              <div className="ud-stat-icon" style={{ background: 'var(--accent-50)', color: 'var(--accent-600)' }}><I.Zap /></div>
              <div><div className="ud-stat-val">{stats.jobs_today}</div><div className="ud-stat-label">Jobs today</div></div>
            </div>
            {isSuperAdmin && user.role === 'admin' && (
              <div className="ud-stat-card">
                <div className="ud-stat-icon" style={{ background: 'var(--amber-50)', color: 'var(--amber)' }}><I.Activity /></div>
                <div><div className="ud-stat-val">{stats.total_tokens.toLocaleString('en-US')}</div><div className="ud-stat-label">Total tokens</div></div>
              </div>
            )}
            {isSuperAdmin && user.role === 'admin' && (
              <div className="ud-stat-card">
                <div className="ud-stat-icon" style={{ background: overLimit ? 'var(--red-50)' : 'var(--green-50)', color: overLimit ? 'var(--red)' : 'var(--green)' }}><I.Sparkles /></div>
                <div>
                  <div className="ud-stat-val" style={{ color: overLimit ? 'var(--red)' : undefined }}>{formatCost(stats.total_spend_usd)}</div>
                  <div className="ud-stat-label">Total spend</div>
                </div>
              </div>
            )}
          </div>

          {isSuperAdmin && user.role === 'admin' && (
            <div className="ud-limit-card">
              <div className="ud-limit-header">
                <div>
                  <div className="ud-limit-title">Spend limit</div>
                  <div className="ud-limit-sub">
                    {limit
                      ? `${formatCost(spend)} used of ${formatCost(limit)} limit`
                      : 'No limit set — this user can spend without restriction'}
                  </div>
                </div>
                <div className="ud-limit-controls">
                  <span style={{ fontSize: 12, color: 'var(--muted)', marginRight: 4 }}>$</span>
                  <input
                    className="ud-limit-input"
                    type="number" min="0" step="0.5" placeholder="No limit"
                    value={limitInput}
                    onChange={e => setLimitInput(e.target.value)}
                  />
                  <button className="btn btn-primary" style={{ padding: '6px 14px', fontSize: 12 }}
                    onClick={saveLimit} disabled={savingLimit}>
                    {savingLimit ? 'Saving…' : 'Set limit'}
                  </button>
                  {limit && (
                    <button className="btn btn-ghost" style={{ padding: '6px 12px', fontSize: 12 }}
                      onClick={() => { setLimitInput(''); conversionAPI.updateUser(user.id, { spend_limit_usd: 0 }).then(() => { setStats(s => s ? { ...s, spend_limit_usd: null } : s); pushToast('Limit removed'); }); }}>
                      Remove
                    </button>
                  )}
                </div>
              </div>
              {limit && (
                <div className="ud-limit-bar-wrap">
                  <div className="ud-limit-bar">
                    <div className="ud-limit-fill" style={{
                      width: `${limitPct}%`,
                      background: limitPct >= 100 ? 'var(--red)' : limitPct >= 80 ? 'var(--amber)' : 'var(--accent)',
                    }} />
                  </div>
                  <span className="ud-limit-pct" style={{ color: overLimit ? 'var(--red)' : 'var(--muted)' }}>
                    {limitPct.toFixed(1)}%
                  </span>
                </div>
              )}
            </div>
          )}

          <div className="ud-meta">
            <div className="ud-meta-item">
              <span className="ud-meta-label">Member since</span>
              <span>{new Date(user.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })}</span>
            </div>
            {stats.last_active_at && (
              <div className="ud-meta-item">
                <span className="ud-meta-label">Last active</span>
                <span>{formatRelative(new Date(stats.last_active_at).getTime())}</span>
              </div>
            )}
            <div className="ud-meta-item">
              <span className="ud-meta-label">Running / Queued</span>
              <span>{stats.running_jobs} / {stats.queued_jobs}</span>
            </div>
            <div className="ud-meta-item">
              <span className="ud-meta-label">Success rate</span>
              <span>{stats.total_jobs > 0 ? ((stats.completed_jobs / stats.total_jobs) * 100).toFixed(1) + '%' : '—'}</span>
            </div>
          </div>
        </>
      )}
    </div>
  );
}


// ---------------------------------------------------------------------------
// Modals
// ---------------------------------------------------------------------------

function CreateUserModal({ isSuperAdmin, onClose, onCreated }: {
  isSuperAdmin: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<'user' | 'admin'>('user');
  const [limit, setLimit] = useState('');
  const [selectedModules, setSelectedModules] = useState<ModuleType[]>([]);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  function toggleModule(mod: ModuleType) {
    setSelectedModules(prev =>
      prev.includes(mod) ? prev.filter(m => m !== mod) : [...prev, mod]
    );
  }

  async function save() {
    if (!username.trim() || !password.trim()) { setError('Username and password required.'); return; }
    setSaving(true); setError('');
    const limitVal = parseFloat(limit);
    try {
      await conversionAPI.createUser({
        username: username.trim(),
        password,
        email: email.trim() || undefined,
        role: isSuperAdmin ? role : 'user',
        spend_limit_usd: !isNaN(limitVal) && limitVal > 0 ? limitVal : undefined,
        module_access: selectedModules,
      });
      onCreated();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || 'Failed to create user');
    } finally { setSaving(false); }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <h2>Create {isSuperAdmin ? 'admin / user' : 'user'}</h2>
          <button className="icon-btn" onClick={onClose}><I.X /></button>
        </div>
        <div className="modal-body">
          <div className="login-field">
            <label>Username</label>
            <input autoFocus value={username} onChange={e => setUsername(e.target.value)} placeholder="e.g. john" />
          </div>
          <div className="login-field">
            <label>Password</label>
            <input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Min 6 characters" />
          </div>
          <div className="login-field">
            <label>Email (optional)</label>
            <input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="user@example.com" />
          </div>
          {isSuperAdmin && (
            <div className="login-field">
              <label>Role</label>
              <div className="toggle-pills">
                <button className={`tp ${role === 'user' ? 'active' : ''}`} onClick={() => setRole('user')}>User</button>
                <button className={`tp ${role === 'admin' ? 'active' : ''}`} onClick={() => setRole('admin')}>Admin</button>
              </div>
            </div>
          )}
          <div className="login-field">
            <label>Module access</label>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {ALL_MODULES.map(mod => (
                <button
                  key={mod}
                  type="button"
                  className={`tp ${selectedModules.includes(mod) ? 'active' : ''}`}
                  onClick={() => toggleModule(mod)}
                  style={{ fontSize: 11 }}
                >
                  {MODULE_LABELS[mod]}
                </button>
              ))}
            </div>
          </div>
          {isSuperAdmin && (
            <div className="login-field">
              <label>Spend limit (USD, optional)</label>
              <input type="number" min="0" step="0.5" value={limit} onChange={e => setLimit(e.target.value)} placeholder="e.g. 10.00 — leave blank for no limit" />
            </div>
          )}
          {error && <div className="login-error">{error}</div>}
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={save} disabled={saving}>
            {saving ? 'Creating…' : 'Create'}
          </button>
        </div>
      </div>
    </div>
  );
}


function EditUserModal({ user, isSuperAdmin, onClose, onSaved }: { user: AuthUser; isSuperAdmin: boolean; onClose: () => void; onSaved: () => void }) {
  const [password, setPassword] = useState('');
  const [email, setEmail] = useState(user.email || '');
  const [limit, setLimit] = useState(user.spend_limit_usd?.toString() ?? '');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  async function save() {
    setSaving(true); setError('');
    const limitVal = parseFloat(limit);
    const patch: Parameters<typeof conversionAPI.updateUser>[1] = {};
    if (password.trim()) patch.password = password;
    if (email.trim() !== (user.email || '')) patch.email = email.trim() || undefined;
    if (isSuperAdmin) patch.spend_limit_usd = !isNaN(limitVal) && limitVal > 0 ? limitVal : 0;
    try {
      await conversionAPI.updateUser(user.id, patch);
      onSaved();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
      setError(msg || 'Update failed');
    } finally { setSaving(false); }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <h2>Edit — {user.username}</h2>
          <button className="icon-btn" onClick={onClose}><I.X /></button>
        </div>
        <div className="modal-body">
          <div className="login-field">
            <label>New password</label>
            <input type="password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Leave blank to keep current" />
          </div>
          <div className="login-field">
            <label>Email</label>
            <input type="email" value={email} onChange={e => setEmail(e.target.value)} placeholder="user@example.com" />
          </div>
          {isSuperAdmin && (
            <div className="login-field">
              <label>Spend limit (USD)</label>
              <input type="number" min="0" step="0.5" value={limit} onChange={e => setLimit(e.target.value)} placeholder="Leave blank for no limit" />
            </div>
          )}
          {error && <div className="login-error">{error}</div>}
        </div>
        <div className="modal-footer">
          <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={save} disabled={saving}>
            {saving ? 'Saving…' : 'Save changes'}
          </button>
        </div>
      </div>
    </div>
  );
}
