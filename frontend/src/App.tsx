import { useCallback, useEffect, useState } from 'react';
import {
  ArrowLeftRight,
  FolderSync,
  GitFork,
  History,
  Search,
  Settings,
  Shield,
  TreePine,
  Users,
} from 'lucide-react';
import { api } from './api';
import type { AuthUser, PersonSummary, TreeGraph, TreeStats } from './types';
import { TreeCanvas } from './components/TreeCanvas';
import { PeopleDirectory } from './components/PeopleDirectory';
import { RelationshipFinder } from './components/RelationshipFinder';
import { ImportExportView } from './components/ImportExportView';
import { HistoryView } from './components/HistoryView';
import { SettingsView } from './components/SettingsView';
import { PersonDrawer } from './components/PersonDrawer';
import { Avatar } from './components/Avatar';

type Tab = 'tree' | 'people' | 'relationships' | 'data' | 'history' | 'settings';

export function App() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authError, setAuthError] = useState('');
  const [tab, setTab] = useState<Tab>('tree');

  const [stats, setStats] = useState<TreeStats | null>(null);
  const [graph, setGraph] = useState<TreeGraph>({ root_id: null, persons: {}, families: [] });
  const [rootId, setRootId] = useState<string | null>(null);
  const [depths, setDepths] = useState({ ancestors: 3, descendants: 2 });
  const [selectedPersonId, setSelectedPersonId] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  // Quick global search dropdown
  const [quickQ, setQuickQ] = useState('');
  const [quickResults, setQuickResults] = useState<PersonSummary[]>([]);

  const loadAll = useCallback(
    async (targetRoot?: string | null, anc = depths.ancestors, desc = depths.descendants) => {
      const [s, g] = await Promise.all([api.stats(), api.getTree(targetRoot, anc, desc)]);
      setStats(s);
      setGraph(g);
      if (g.root_id && !targetRoot) {
        setRootId(g.root_id);
      }
    },
    [depths.ancestors, depths.descendants],
  );

  useEffect(() => {
    api
      .authMe()
      .then((u) => {
        setUser(u);
        return loadAll();
      })
      .catch((err) => {
        setAuthError(err instanceof Error ? err.message : 'Unable to authenticate');
      });
  }, [loadAll]);

  useEffect(() => {
    if (!quickQ.trim()) {
      setQuickResults([]);
      return;
    }
    const t = setTimeout(() => {
      api
        .listPersons({ q: quickQ, limit: 8 })
        .then((r) => setQuickResults(r.items))
        .catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [quickQ]);

  const handleFocusInTree = (id: string) => {
    setRootId(id);
    setTab('tree');
    loadAll(id, depths.ancestors, depths.descendants);
  };

  const handleMutated = () => {
    setRefreshKey((k) => k + 1);
    loadAll(rootId, depths.ancestors, depths.descendants);
  };

  if (authError) {
    return (
      <div className="min-h-screen flex items-center justify-center p-6">
        <div className="bg-white rounded-2xl border border-stoneborder shadow-lg max-w-md w-full p-8 text-center space-y-3">
          <div className="w-12 h-12 rounded-xl bg-red-50 text-red-600 flex items-center justify-center mx-auto">
            <Shield className="w-6 h-6" />
          </div>
          <h1 className="font-serif text-xl font-bold text-ink">Access Required</h1>
          <p className="text-sm text-stone-600">{authError}</p>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-stone-500">
        Loading Treewalk…
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-stoneborder">
        <div className="max-w-7xl mx-auto px-4 h-[72px] flex items-center justify-between gap-4">
          {/* Brand */}
          <div className="flex items-center gap-3 shrink-0">
            <div className="w-9 h-9 rounded-xl bg-forest-600 text-white flex items-center justify-center shadow-sm">
              <TreePine className="w-5 h-5" />
            </div>
            <div className="hidden sm:block">
              <div className="font-serif font-bold text-base leading-tight text-ink">
                {stats?.tree_name || 'Treewalk'}
              </div>
              <div className="text-[11px] text-stone-500">
                {stats ? `${stats.persons} people · ${stats.families} families` : 'Family Archive'}
              </div>
            </div>
          </div>

          {/* Nav tabs */}
          <nav className="flex items-center gap-1 bg-parchment p-1 rounded-xl border border-stoneborder">
            {(
              [
                ['tree', 'Tree', GitFork, true],
                ['people', 'People', Users, true],
                ['relationships', 'Kinship', ArrowLeftRight, true],
                ['data', 'Import / Export', FolderSync, true],
                ['history', 'History', History, user.can_edit],
                ['settings', 'Settings', Settings, user.can_manage_users],
              ] as const
            )
              .filter(([, , , visible]) => visible)
              .map(([id, label, Icon]) => (
                <button
                  key={id}
                  onClick={() => setTab(id)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition ${
                    tab === id
                      ? 'bg-white text-forest-700 shadow-sm border border-stoneborder/70'
                      : 'text-stone-600 hover:text-ink'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  <span className="hidden md:inline">{label}</span>
                </button>
              ))}
          </nav>

          {/* Quick jump search + RBAC user pill */}
          <div className="flex items-center gap-3">
            <div className="relative hidden lg:block w-56">
              <Search className="w-3.5 h-3.5 text-stone-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                value={quickQ}
                onChange={(e) => setQuickQ(e.target.value)}
                placeholder="Jump to person…"
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg bg-parchment border border-stoneborder focus:outline-none focus:border-forest-600"
              />
              {quickResults.length > 0 && (
                <div className="absolute right-0 mt-1.5 w-72 bg-white rounded-xl border border-stoneborder shadow-lg py-1 z-50">
                  {quickResults.map((p) => (
                    <button
                      key={p.id}
                      onClick={() => {
                        setQuickQ('');
                        setQuickResults([]);
                        setSelectedPersonId(p.id);
                        handleFocusInTree(p.id);
                      }}
                      className="w-full flex items-center gap-2 px-3 py-2 hover:bg-parchment text-left text-xs"
                    >
                      <Avatar person={p} size="sm" />
                      <div className="truncate">
                        <div className="font-semibold text-ink truncate">{p.full_name}</div>
                        <div className="text-stone-500">{p.birth_year || '—'}</div>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div
              className="flex items-center gap-2 px-2.5 py-1.5 rounded-xl bg-parchment border border-stoneborder text-xs"
              title={`Signed in via proxy auth (${user.roles.join(', ')})`}
            >
              <span className="font-medium text-ink hidden sm:inline max-w-[130px] truncate">
                {user.display_name}
              </span>
              <span
                className={`px-1.5 py-0.5 rounded-md text-[10px] font-semibold uppercase tracking-wide ${
                  user.can_admin
                    ? 'bg-forest-600 text-white'
                    : user.can_edit
                      ? 'bg-amberwarm text-white'
                      : 'bg-stone-200 text-stone-700'
                }`}
              >
                {user.primary_role}
              </span>
            </div>
          </div>
        </div>
      </header>

      {/* Active view */}
      <main className="flex-1">
        {tab === 'tree' && (
          <TreeCanvas
            graph={graph}
            selectedPersonId={selectedPersonId}
            ancestorsDepth={depths.ancestors}
            descendantsDepth={depths.descendants}
            onChangeDepth={(anc, desc) => {
              setDepths({ ancestors: anc, descendants: desc });
              loadAll(rootId, anc, desc);
            }}
            onSelectPerson={setSelectedPersonId}
            onFocusPerson={handleFocusInTree}
          />
        )}

        {tab === 'people' && (
          <PeopleDirectory
            user={user}
            stats={stats}
            refreshKey={refreshKey}
            onSelectPerson={setSelectedPersonId}
            onFocusInTree={handleFocusInTree}
            onMutated={handleMutated}
          />
        )}

        {tab === 'relationships' && (
          <RelationshipFinder onSelectPerson={setSelectedPersonId} />
        )}

        {tab === 'data' && <ImportExportView user={user} onImported={handleMutated} />}

        {tab === 'history' && user.can_edit && (
          <HistoryView user={user} onRestored={handleMutated} />
        )}

        {tab === 'settings' && user.can_manage_users && (
          <SettingsView user={user} stats={stats} onUpdated={handleMutated} />
        )}
      </main>

      {/* Slide-over Person Profile Drawer */}
      <PersonDrawer
        personId={selectedPersonId}
        user={user}
        onClose={() => setSelectedPersonId(null)}
        onSelectPerson={setSelectedPersonId}
        onFocusInTree={handleFocusInTree}
        onMutated={handleMutated}
      />
    </div>
  );
}
export default App;
