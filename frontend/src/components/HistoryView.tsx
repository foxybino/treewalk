import React, { useEffect, useState } from 'react';
import {
  Camera,
  ChevronDown,
  ChevronRight,
  Clock,
  History,
  RotateCcw,
  Trash2,
} from 'lucide-react';
import { api } from '../api';
import type { AuditEntry, AuthUser, SnapshotRecord } from '../types';

interface Props {
  user: AuthUser;
  onRestored: () => void;
}

function parseJsonSafe(raw: string): Record<string, unknown> | null {
  if (!raw) return null;
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return null;
  }
}

function DiffBlock({ beforeRaw, afterRaw }: { beforeRaw: string; afterRaw: string }) {
  const before = parseJsonSafe(beforeRaw);
  const after = parseJsonSafe(afterRaw);
  if (!before && !after) return null;

  const keys = Array.from(new Set([...Object.keys(before || {}), ...Object.keys(after || {})]));
  const changed = keys.filter((k) => JSON.stringify(before?.[k]) !== JSON.stringify(after?.[k]));

  if (changed.length === 0) return null;

  return (
    <div className="mt-2 rounded-lg bg-parchment border border-stoneborder p-3 text-xs space-y-1.5">
      {changed.map((k) => (
        <div key={k} className="grid grid-cols-1 sm:grid-cols-3 gap-1">
          <span className="font-mono font-semibold text-stone-600">{k}</span>
          <span className="text-red-700 bg-red-50 px-1.5 py-0.5 rounded break-words">
            {before && before[k] !== undefined && before[k] !== '' ? String(before[k]) : '—'}
          </span>
          <span className="text-forest-800 bg-forest-50 px-1.5 py-0.5 rounded break-words">
            {after && after[k] !== undefined && after[k] !== '' ? String(after[k]) : '—'}
          </span>
        </div>
      ))}
    </div>
  );
}

export function HistoryView({ user, onRestored }: Props) {
  const [snapshots, setSnapshots] = useState<SnapshotRecord[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [snapLabel, setSnapLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  // Filters
  const [actorFilter, setActorFilter] = useState('');
  const [entityFilter, setEntityFilter] = useState('');
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const loadAll = async () => {
    try {
      const [snaps, log] = await Promise.all([
        api.listSnapshots(),
        api.listAudit({
          actor_email: actorFilter,
          entity_type: entityFilter,
          limit: 150,
        }),
      ]);
      setSnapshots(snaps);
      setAudit(log.items);
      setAuditTotal(log.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load history');
    }
  };

  useEffect(() => {
    loadAll();
  }, [actorFilter, entityFilter]);

  const handleCreateSnapshot = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const snap = await api.createSnapshot(snapLabel);
      setSnapLabel('');
      setNotice(`Created snapshot "${snap.label}".`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create snapshot');
    } finally {
      setBusy(false);
    }
  };

  const handleRestore = async (snap: SnapshotRecord) => {
    if (
      !window.confirm(
        `Restore "${snap.label}" (${snap.person_count} people, ${snap.family_count} families)?\n\nA safety snapshot of the current tree will be created automatically first.`,
      )
    ) {
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const res = await api.restoreSnapshot(snap.id);
      setNotice(
        `Restored "${res.restored_snapshot.label}". Safety snapshot saved as "${res.safety_snapshot.label}".`,
      );
      await loadAll();
      onRestored();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Rollback failed');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSnapshot = async (snap: SnapshotRecord) => {
    if (!window.confirm(`Delete snapshot "${snap.label}"?`)) return;
    await api.deleteSnapshot(snap.id);
    await loadAll();
  };

  const triggerLabel: Record<SnapshotRecord['trigger_type'], string> = {
    manual: 'Manual',
    auto_pre_import: 'Pre-Import',
    auto_pre_rollback: 'Pre-Rollback',
  };

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 space-y-8">
      <div>
        <h2 className="font-serif text-2xl font-bold text-ink">Change History & Snapshots</h2>
        <p className="text-sm text-stone-600 mt-1">
          Monitor every edit across the family tree and roll back safely to any point-in-time snapshot.
        </p>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-3.5 rounded-xl bg-forest-50 border border-forest-100 text-forest-800 text-sm">
          {notice}
        </div>
      )}

      {/* Snapshots & Rollback */}
      <section className="bg-white rounded-2xl border border-stoneborder p-6 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Camera className="w-5 h-5 text-forest-600" />
            <h3 className="font-serif text-lg font-semibold text-ink">
              Snapshots & Rollback ({snapshots.length})
            </h3>
          </div>
          {user.can_admin && (
            <form onSubmit={handleCreateSnapshot} className="flex gap-2">
              <input
                value={snapLabel}
                onChange={(e) => setSnapLabel(e.target.value)}
                placeholder="Snapshot label (optional)"
                className="text-xs border border-stoneborder rounded-lg px-3 py-2 w-56"
              />
              <button
                type="submit"
                disabled={busy}
                className="px-3.5 py-2 rounded-lg bg-forest-600 text-white text-xs font-medium hover:bg-forest-700 disabled:opacity-50"
              >
                Take Snapshot
              </button>
            </form>
          )}
        </div>

        {snapshots.length === 0 ? (
          <p className="text-xs text-stone-500">
            No snapshots yet. Take a manual snapshot above, or one will be created automatically before any import or rollback.
          </p>
        ) : (
          <div className="divide-y divide-stoneborder border border-stoneborder rounded-xl overflow-hidden">
            {snapshots.map((s) => (
              <div
                key={s.id}
                className="px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white hover:bg-parchment/40"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-medium text-sm text-ink">{s.label}</span>
                    <span className="text-[10px] uppercase font-semibold px-2 py-0.5 rounded-full bg-stone-100 text-stone-600 border border-stoneborder">
                      {triggerLabel[s.trigger_type]}
                    </span>
                  </div>
                  <div className="text-xs text-stone-500 mt-0.5">
                    {new Date(s.created_at).toLocaleString()} · by {s.created_by} ·{' '}
                    {s.person_count} people · {s.family_count} families · {s.event_count} events
                  </div>
                </div>

                {user.can_admin && (
                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      onClick={() => handleRestore(s)}
                      disabled={busy}
                      className="inline-flex items-center gap-1 text-xs font-medium px-3 py-1.5 rounded-lg bg-amberwarm/10 text-amberwarm hover:bg-amberwarm/20 border border-amberwarm/30"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> Restore
                    </button>
                    <button
                      onClick={() => handleDeleteSnapshot(s)}
                      disabled={busy}
                      className="p-1.5 rounded-lg text-stone-400 hover:text-red-600 hover:bg-red-50"
                      title="Delete snapshot"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Change Log */}
      <section className="bg-white rounded-2xl border border-stoneborder p-6 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <History className="w-5 h-5 text-forest-600" />
            <h3 className="font-serif text-lg font-semibold text-ink">
              Change Log ({auditTotal})
            </h3>
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              value={actorFilter}
              onChange={(e) => setActorFilter(e.target.value)}
              placeholder="Filter by user email…"
              className="text-xs border border-stoneborder rounded-lg px-3 py-1.5"
            />
            <select
              value={entityFilter}
              onChange={(e) => setEntityFilter(e.target.value)}
              className="text-xs border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
            >
              <option value="">All types</option>
              <option value="person">Person</option>
              <option value="family">Family</option>
              <option value="event">Event</option>
              <option value="note">Note</option>
              <option value="media">Media</option>
              <option value="user">User Role</option>
              <option value="snapshot">Snapshot</option>
            </select>
          </div>
        </div>

        <div className="divide-y divide-stoneborder">
          {audit.length === 0 && (
            <p className="text-xs text-stone-500 py-4">No matching changes recorded yet.</p>
          )}
          {audit.map((entry) => {
            const hasDiff = Boolean(entry.before_json || entry.after_json);
            const isOpen = expandedId === entry.id;
            return (
              <div key={entry.id} className="py-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap text-xs">
                      <span className="font-semibold text-ink">{entry.actor_email}</span>
                      <span className="px-2 py-0.5 rounded-full bg-forest-50 text-forest-700 font-medium capitalize">
                        {entry.action}
                      </span>
                      <span className="text-stone-500">{entry.entity_type}</span>
                      {entry.summary && (
                        <span className="text-stone-700 font-medium">· {entry.summary}</span>
                      )}
                    </div>
                    <div className="text-[11px] text-stone-400 flex items-center gap-1 mt-1">
                      <Clock className="w-3 h-3" />
                      {new Date(entry.created_at).toLocaleString()}
                    </div>
                  </div>
                  {hasDiff && (
                    <button
                      onClick={() => setExpandedId(isOpen ? null : entry.id)}
                      className="inline-flex items-center gap-1 text-xs text-forest-700 hover:underline shrink-0"
                    >
                      {isOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
                      Diff
                    </button>
                  )}
                </div>
                {hasDiff && isOpen && (
                  <DiffBlock beforeRaw={entry.before_json} afterRaw={entry.after_json} />
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
