import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeftRight,
  Download,
  FolderSync,
  GitFork,
  History,
  Menu,
  RotateCcw,
  Search,
  Settings,
  Shield,
  TreePine,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import { api, IS_DEMO_MODE } from './api';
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
  const [fullTree, setFullTree] = useState(false);
  const [expandedIds, setExpandedIds] = useState<string[]>([]);
  const [selectedPersonId, setSelectedPersonId] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  // Quick global search dropdown
  const [quickQ, setQuickQ] = useState('');
  const [quickResults, setQuickResults] = useState<PersonSummary[]>([]);

  // Upper-right hamburger menu & global Add New Person modal
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [showAddPerson, setShowAddPerson] = useState(false);
  const [addPersonError, setAddPersonError] = useState('');
  const [newPersonForm, setNewPersonForm] = useState({
    given_name: '',
    middle_name: '',
    surname: '',
    sex: 'U',
    birth_date: '',
    birth_place: '',
    death_date: '',
    death_place: '',
    is_living: false,
  });

  useEffect(() => {
    if (!menuOpen) return;
    const onPointerDown = (e: MouseEvent | TouchEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setMenuOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('touchstart', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('touchstart', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [menuOpen]);

  const loadAll = useCallback(
    async (
      targetRoot?: string | null,
      isFull = false,
      expIds: string[] = [],
    ) => {
      const [s, g] = await Promise.all([
        api.stats(),
        api.getTree(targetRoot, 2, 2, isFull, expIds),
      ]);
      setStats(s);
      setGraph(g);
      if (g.root_id && !targetRoot) {
        setRootId(g.root_id);
      }
    },
    [],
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
    setExpandedIds([]);
    setTab('tree');
    loadAll(id, fullTree, []);
  };

  const handleExpandPerson = (personId: string) => {
    const next = expandedIds.includes(personId) ? expandedIds : [...expandedIds, personId];
    setExpandedIds(next);
    loadAll(rootId, false, next);
  };

  const handleMutated = () => {
    setRefreshKey((k) => k + 1);
    loadAll(rootId, fullTree, expandedIds);
  };

  const handleCreatePerson = async (e: React.FormEvent) => {
    e.preventDefault();
    setAddPersonError('');
    try {
      const created = await api.createPerson(newPersonForm);
      setShowAddPerson(false);
      setNewPersonForm({
        given_name: '',
        middle_name: '',
        surname: '',
        sex: 'U',
        birth_date: '',
        birth_place: '',
        death_date: '',
        death_place: '',
        is_living: false,
      });
      setRefreshKey((k) => k + 1);
      await loadAll(rootId, fullTree, expandedIds);
      setSelectedPersonId(created.id);
    } catch (err) {
      setAddPersonError(err instanceof Error ? err.message : 'Failed to create person');
    }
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
      <div className="min-h-screen flex flex-col items-center justify-center gap-2 text-sm text-stone-600 px-6 text-center">
        <div className="w-10 h-10 rounded-xl bg-forest-600 text-white flex items-center justify-center shadow-sm mb-1">
          <TreePine className="w-5 h-5 animate-pulse" />
        </div>
        <div className="font-serif font-semibold text-base text-ink">
          {IS_DEMO_MODE ? 'Starting Treewalk in your browser (Pyodide)…' : 'Loading Treewalk…'}
        </div>
        {IS_DEMO_MODE && (
          <p className="text-xs text-stone-500 max-w-sm">
            Loading Python &amp; SQLite in WebAssembly. No data leaves your device.
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="min-h-screen flex flex-col">
      {/* Persistent Browser-Only PWA Demo Warning Banner */}
      {IS_DEMO_MODE && (
        <div className="bg-amber-50 border-b border-amber-200 text-amber-950 px-3 sm:px-4 py-2 text-xs">
          <div className="max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 min-w-0">
              <AlertTriangle className="w-4 h-4 text-amberwarm shrink-0" />
              <span>
                <strong>Browser-Only Demo (Pyodide PWA):</strong> Changes are saved only in this
                browser&apos;s local storage and will be lost if you clear site data or switch
                devices. <strong>Export regularly</strong> to keep a permanent copy.
              </span>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => api.downloadExport('gedcom7-zip')}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-amberwarm text-white font-medium hover:opacity-90"
              >
                <Download className="w-3.5 h-3.5" /> Export Backup (.gdz)
              </button>
              <button
                type="button"
                onClick={async () => {
                  if (!window.confirm('Reset the demo back to the sample Alder & Holloway tree?')) return;
                  await api.resetDemo();
                  setSelectedPersonId(null);
                  setRootId(null);
                  setExpandedIds([]);
                  await loadAll(null, fullTree, []);
                  setRefreshKey((k) => k + 1);
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-amber-300 bg-white text-amber-900 font-medium hover:bg-amber-100"
              >
                <RotateCcw className="w-3.5 h-3.5" /> Reset Demo
              </button>
            </div>
          </div>
        </div>
      )}
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 bg-white/95 backdrop-blur border-b border-stoneborder">
        <div className="max-w-7xl mx-auto px-3 sm:px-4 h-16 flex items-center justify-between gap-2 sm:gap-4">
          {/* Brand */}
          <button
            onClick={() => setTab('tree')}
            className="flex items-center gap-2.5 shrink-0 text-left"
          >
            <div className="w-9 h-9 rounded-xl bg-forest-600 text-white flex items-center justify-center shadow-sm">
              <TreePine className="w-5 h-5" />
            </div>
            <div className="hidden sm:block">
              <div className="font-serif font-bold text-base leading-tight text-ink">
                {stats?.tree_name || 'Treewalk'}
              </div>
              <div className="text-[11px] text-stone-500">
                {stats && typeof stats.persons === 'number' && typeof stats.families === 'number'
                  ? `${stats.persons} people · ${stats.families} families`
                  : 'Family Archive'}
              </div>
            </div>
          </button>

          {/* Primary Nav tabs */}
          {(() => {
            const hasTreeData = (stats?.persons ?? 0) > 0;
            return (
              <nav
                className="flex items-center gap-1 bg-parchment p-1 rounded-xl border border-stoneborder"
                aria-label="Primary navigation"
              >
                {(
                  [
                    ['tree', 'Tree', GitFork],
                    ['people', 'People', Users],
                    ['relationships', 'Kinship', ArrowLeftRight],
                  ] as const
                ).map(([id, label, Icon]) => (
                  <button
                    key={id}
                    type="button"
                    disabled={!hasTreeData}
                    onClick={() => hasTreeData && setTab(id)}
                    title={!hasTreeData ? 'Add a person or import a tree first' : undefined}
                    className={`inline-flex items-center gap-1.5 px-3 py-2 sm:py-1.5 rounded-lg text-xs font-medium transition ${
                      !hasTreeData
                        ? 'text-stone-400 opacity-50 cursor-not-allowed'
                        : tab === id
                          ? 'bg-white text-forest-700 shadow-sm border border-stoneborder/70'
                          : 'text-stone-600 hover:text-ink'
                    }`}
                  >
                    <Icon className="w-4 h-4 sm:w-3.5 sm:h-3.5" />
                    <span>{label}</span>
                  </button>
                ))}
              </nav>
            );
          })()}

          {/* Quick jump search + user name + hamburger menu */}
          <div className="flex items-center gap-2 sm:gap-3">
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

            <div className="relative flex items-center gap-2" ref={menuRef}>
              <span className="text-xs font-medium text-stone-700 hidden sm:inline max-w-[140px] truncate">
                {user.display_name}
              </span>
              <button
                onClick={() => setMenuOpen((o) => !o)}
                aria-label="Open menu"
                aria-expanded={menuOpen}
                className={`p-2 rounded-xl border transition ${
                  menuOpen || tab === 'data' || tab === 'history' || tab === 'settings'
                    ? 'bg-forest-50 border-forest-600/40 text-forest-700'
                    : 'bg-parchment border-stoneborder text-stone-700 hover:bg-stone-100'
                }`}
              >
                {menuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
              </button>

              {menuOpen && (
                <div className="absolute right-0 top-full mt-2 w-56 bg-white rounded-2xl border border-stoneborder shadow-xl py-1.5 z-50">
                  <div className="px-3.5 py-2 border-b border-stoneborder">
                    <div className="text-xs font-semibold text-ink truncate">{user.display_name}</div>
                    <div className="text-[11px] text-stone-500 truncate">{user.email}</div>
                  </div>
                  <div className="py-1">
                    {user.can_edit && (
                      <button
                        onClick={() => {
                          setAddPersonError('');
                          setShowAddPerson(true);
                          setMenuOpen(false);
                        }}
                        className="w-full flex items-center gap-2.5 px-3.5 py-2.5 text-sm text-left text-forest-700 font-medium hover:bg-forest-50 transition"
                      >
                        <UserPlus className="w-4 h-4 shrink-0" />
                        Add New Person
                      </button>
                    )}
                    <button
                      onClick={() => {
                        setTab('data');
                        setMenuOpen(false);
                      }}
                      className={`w-full flex items-center gap-2.5 px-3.5 py-2.5 text-sm text-left transition ${
                        tab === 'data'
                          ? 'bg-forest-50 text-forest-700 font-medium'
                          : 'text-ink hover:bg-parchment'
                      }`}
                    >
                      <FolderSync className="w-4 h-4 shrink-0" />
                      Import / Export
                    </button>
                    {user.can_edit && (
                      <button
                        onClick={() => {
                          setTab('history');
                          setMenuOpen(false);
                        }}
                        className={`w-full flex items-center gap-2.5 px-3.5 py-2.5 text-sm text-left transition ${
                          tab === 'history'
                            ? 'bg-forest-50 text-forest-700 font-medium'
                            : 'text-ink hover:bg-parchment'
                        }`}
                      >
                        <History className="w-4 h-4 shrink-0" />
                        History &amp; Snapshots
                      </button>
                    )}
                    {user.can_manage_users && (
                      <button
                        onClick={() => {
                          setTab('settings');
                          setMenuOpen(false);
                        }}
                        className={`w-full flex items-center gap-2.5 px-3.5 py-2.5 text-sm text-left transition ${
                          tab === 'settings'
                            ? 'bg-forest-50 text-forest-700 font-medium'
                            : 'text-ink hover:bg-parchment'
                        }`}
                      >
                        <Settings className="w-4 h-4 shrink-0" />
                        Settings
                      </button>
                    )}
                  </div>
                </div>
              )}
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
            fullTree={fullTree}
            onToggleFullTree={(nextFull) => {
              setFullTree(nextFull);
              setExpandedIds([]);
              loadAll(rootId, nextFull, []);
            }}
            onExpandPerson={handleExpandPerson}
            onSelectPerson={setSelectedPersonId}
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

      {/* Global Add New Person Modal (for Editors and above) */}
      {showAddPerson && user.can_edit && (
        <div
          className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4"
          onClick={() => setShowAddPerson(false)}
        >
          <form
            onSubmit={handleCreatePerson}
            onClick={(e) => e.stopPropagation()}
            className="bg-white rounded-2xl border border-stoneborder shadow-xl max-w-md w-full p-6 space-y-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-serif text-xl font-bold text-ink">Add New Person</h3>
              <button
                type="button"
                onClick={() => setShowAddPerson(false)}
                className="p-1 text-stone-500 hover:text-ink"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            {addPersonError && (
              <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs">
                {addPersonError}
              </div>
            )}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                required
                placeholder="Given name"
                value={newPersonForm.given_name}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, given_name: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <input
                placeholder="Middle name"
                value={newPersonForm.middle_name}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, middle_name: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                placeholder="Surname"
                value={newPersonForm.surname}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, surname: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <select
                value={newPersonForm.sex}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, sex: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
              >
                <option value="U">Sex: Unknown</option>
                <option value="M">Male</option>
                <option value="F">Female</option>
                <option value="X">Other</option>
              </select>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                placeholder="Birth date (e.g. 1954)"
                value={newPersonForm.birth_date}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, birth_date: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <input
                placeholder="Birth place"
                value={newPersonForm.birth_place}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, birth_place: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                placeholder="Death date (optional)"
                value={newPersonForm.death_date}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, death_date: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <input
                placeholder="Death place (optional)"
                value={newPersonForm.death_place}
                onChange={(e) => setNewPersonForm({ ...newPersonForm, death_place: e.target.value })}
                className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowAddPerson(false)}
                className="px-4 py-2 rounded-lg border border-stoneborder text-sm"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-forest-600 text-white text-sm font-medium hover:bg-forest-700"
              >
                Create Person
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
export default App;
