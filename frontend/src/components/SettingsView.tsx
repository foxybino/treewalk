import React, { useEffect, useState } from 'react';
import { Check, Crown, RefreshCw, Shield, UserPlus, Users } from 'lucide-react';
import { api } from '../api';
import type { AppRole, AppUserRecord, AuthUser, TreeStats } from '../types';

interface Props {
  user: AuthUser;
  stats: TreeStats | null;
  onUpdated: () => void;
}

const ROLE_OPTIONS: { value: AppRole; label: string; desc: string }[] = [
  { value: 'default', label: 'Default (Proxy Auth)', desc: 'Inherits role from proxy auth headers' },
  { value: 'viewer', label: 'Viewer', desc: 'Read-only browsing, search, and export' },
  { value: 'editor', label: 'Editor', desc: 'Create/edit/delete people, events, relationships, and view history' },
  { value: 'admin', label: 'Admin', desc: 'Editor + bulk imports, snapshots, and rollback' },
  { value: 'super_admin', label: 'Super Admin', desc: 'Full control including user role management' },
];

export function SettingsView({ user, stats, onUpdated }: Props) {
  const [users, setUsers] = useState<AppUserRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Tree display name
  const [treeName, setTreeName] = useState(stats?.tree_name || 'Family Tree');

  // Pre-assign user form
  const [newEmail, setNewEmail] = useState('');
  const [newRole, setNewRole] = useState<AppRole>('editor');

  const loadUsers = async () => {
    setLoading(true);
    setError('');
    try {
      const list = await api.listUsers();
      setUsers(list);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load users');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadUsers();
  }, []);

  useEffect(() => {
    if (stats?.tree_name) setTreeName(stats.tree_name);
  }, [stats?.tree_name]);

  const handleSaveTreeName = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setNotice('');
    try {
      await api.updateSettings({ tree_name: treeName });
      setNotice('Tree settings saved.');
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save tree settings');
    }
  };

  const handleRoleChange = async (email: string, role: AppRole) => {
    setError('');
    setNotice('');
    try {
      const updated = await api.updateUserRole(email, role);
      setUsers((prev) => prev.map((u) => (u.email === email ? updated : u)));
      setNotice(`Updated ${email} to ${role}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update role');
    }
  };

  const handlePreassign = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEmail.trim()) return;
    setError('');
    setNotice('');
    try {
      await api.preassignUser({ email: newEmail.trim(), app_role: newRole });
      setNewEmail('');
      setNotice(`Assigned ${newRole} role to ${newEmail.trim()}.`);
      await loadUsers();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to assign role');
    }
  };

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-8 space-y-8">
      <div>
        <h2 className="font-serif text-2xl font-bold text-ink">Settings & Internal RBAC</h2>
        <p className="text-sm text-stone-600 mt-1">
          Assign Treewalk roles to users who have signed in via proxy auth, or pre-assign roles by email.
        </p>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-3.5 rounded-xl bg-forest-50 border border-forest-100 text-forest-800 text-sm flex items-center gap-2">
          <Check className="w-4 h-4 text-forest-600" /> {notice}
        </div>
      )}

      {/* General Tree Settings */}
      <section className="bg-white rounded-2xl border border-stoneborder p-6 shadow-sm space-y-4">
        <h3 className="font-serif text-lg font-semibold text-ink">Tree Display</h3>
        <form onSubmit={handleSaveTreeName} className="flex flex-col sm:flex-row gap-3">
          <input
            value={treeName}
            onChange={(e) => setTreeName(e.target.value)}
            required
            placeholder="Family Tree Name"
            className="flex-1 text-sm border border-stoneborder rounded-xl px-3.5 py-2.5"
          />
          <button
            type="submit"
            className="px-5 py-2.5 rounded-xl bg-forest-600 text-white text-sm font-medium hover:bg-forest-700"
          >
            Save Name
          </button>
        </form>
      </section>

      {/* Role Legend */}
      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {ROLE_OPTIONS.map((r) => (
          <div key={r.value} className="bg-white rounded-xl border border-stoneborder p-3.5">
            <div className="text-xs font-semibold text-ink">{r.label}</div>
            <p className="text-[11px] text-stone-500 mt-1 leading-relaxed">{r.desc}</p>
          </div>
        ))}
      </section>

      {/* Pre-assign Role */}
      <section className="bg-white rounded-2xl border border-stoneborder p-6 shadow-sm space-y-4">
        <div className="flex items-center gap-2">
          <UserPlus className="w-4 h-4 text-forest-600" />
          <h3 className="font-serif text-lg font-semibold text-ink">Pre-Assign Role by Email</h3>
        </div>
        <form onSubmit={handlePreassign} className="flex flex-col sm:flex-row gap-3">
          <input
            type="email"
            required
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            placeholder="family.member@gmail.com"
            className="flex-1 text-sm border border-stoneborder rounded-xl px-3.5 py-2.5"
          />
          <select
            value={newRole}
            onChange={(e) => setNewRole(e.target.value as AppRole)}
            className="text-sm border border-stoneborder rounded-xl px-3.5 py-2.5 bg-white"
          >
            {ROLE_OPTIONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
          <button
            type="submit"
            className="px-5 py-2.5 rounded-xl bg-forest-600 text-white text-sm font-medium hover:bg-forest-700"
          >
            Assign Role
          </button>
        </form>
      </section>

      {/* Users Table */}
      <section className="bg-white rounded-2xl border border-stoneborder shadow-sm overflow-hidden">
        <div className="px-6 py-4 border-b border-stoneborder flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Users className="w-4 h-4 text-forest-600" />
            <h3 className="font-serif text-lg font-semibold text-ink">Users ({users.length})</h3>
          </div>
          <div className="flex items-center gap-3">
            <span className="text-xs text-stone-500 hidden sm:inline">
              Signed in as <strong>{user.email}</strong>
            </span>
            <button
              type="button"
              onClick={loadUsers}
              disabled={loading}
              className="inline-flex items-center gap-1 text-xs px-2.5 py-1.5 rounded-lg border border-stoneborder bg-parchment hover:bg-stone-100 text-stone-700 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        {loading ? (
          <div className="p-6 text-sm text-stone-500">Loading users…</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-parchment/80 text-xs uppercase tracking-wider text-stone-500 border-b border-stoneborder">
                <tr>
                  <th className="px-5 py-3">User</th>
                  <th className="px-5 py-3">Proxy Auth</th>
                  <th className="px-5 py-3">Last Seen</th>
                  <th className="px-5 py-3">Treewalk Role</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stoneborder">
                {users.map((u) => (
                  <tr key={u.email} className="hover:bg-parchment/40">
                    <td className="px-5 py-3.5">
                      <div className="font-medium text-ink flex items-center gap-1.5">
                        {u.is_founder && <Crown className="w-3.5 h-3.5 text-amberwarm" />}
                        {u.email}
                      </div>
                      {u.display_name && u.display_name !== u.email && (
                        <div className="text-xs text-stone-500">{u.display_name}</div>
                      )}
                    </td>
                    <td className="px-5 py-3.5">
                      <div className="flex flex-wrap gap-1">
                        {u.homelab_roles_list.length > 0 ? (
                          u.homelab_roles_list.map((hr) => (
                            <span
                              key={hr}
                              className="text-[11px] px-2 py-0.5 rounded-full bg-stone-100 text-stone-700 border border-stoneborder"
                            >
                              {hr}
                            </span>
                          ))
                        ) : (
                          <span className="text-xs text-stone-400">Not signed in yet</span>
                        )}
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-stone-500 whitespace-nowrap">
                      {u.last_seen_at ? new Date(u.last_seen_at).toLocaleString() : '—'}
                    </td>
                    <td className="px-5 py-3.5">
                      {u.is_founder ? (
                        <span className="inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-lg bg-forest-600 text-white">
                          <Shield className="w-3 h-3" /> Founder (Immutable)
                        </span>
                      ) : (
                        <select
                          value={u.app_role}
                          onChange={(e) => handleRoleChange(u.email, e.target.value as AppRole)}
                          className="text-xs border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white font-medium text-ink"
                        >
                          {ROLE_OPTIONS.map((r) => (
                            <option key={r.value} value={r.value}>
                              {r.label}
                            </option>
                          ))}
                        </select>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
