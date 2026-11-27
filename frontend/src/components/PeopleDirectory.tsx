import React, { useEffect, useState } from 'react';
import { Camera, Focus, Plus, Search, X } from 'lucide-react';
import { api, formatLifespan } from '../api';
import type { AuthUser, PersonSummary, TreeStats } from '../types';
import { Avatar } from './Avatar';

interface Props {
  user: AuthUser;
  stats: TreeStats | null;
  refreshKey: number;
  onSelectPerson: (id: string) => void;
  onFocusInTree: (id: string) => void;
  onMutated: () => void;
}

export function PeopleDirectory({
  user,
  stats,
  refreshKey,
  onSelectPerson,
  onFocusInTree,
  onMutated,
}: Props) {
  const [query, setQuery] = useState('');
  const [surname, setSurname] = useState('');
  const [hasPhoto, setHasPhoto] = useState(false);
  const [items, setItems] = useState<PersonSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);

  // Create person modal
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({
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
    const timer = setTimeout(() => {
      setLoading(true);
      api
        .listPersons({ q: query, surname, has_photo: hasPhoto || undefined, limit: 200 })
        .then((res) => {
          setItems(res.items);
          setTotal(res.total);
        })
        .finally(() => setLoading(false));
    }, 150);
    return () => clearTimeout(timer);
  }, [query, surname, hasPhoto, refreshKey]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    const created = await api.createPerson(form);
    setShowCreate(false);
    setForm({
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
    onMutated();
    onSelectPerson(created.id);
  };

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6 space-y-5">
      {/* Search & action bar */}
      <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between">
        <div className="relative flex-1 max-w-xl">
          <Search className="w-4 h-4 text-stone-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by name, maiden name, year, or place…"
            className="w-full pl-10 pr-9 py-2.5 rounded-xl bg-white border border-stoneborder text-sm focus:outline-none focus:ring-2 focus:ring-forest-600/30 focus:border-forest-600"
          />
          {query && (
            <button
              onClick={() => setQuery('')}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-stone-400 hover:text-ink"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => setHasPhoto((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-medium border transition ${
              hasPhoto
                ? 'bg-forest-600 text-white border-forest-600'
                : 'bg-white text-stone-700 border-stoneborder hover:bg-stone-50'
            }`}
          >
            <Camera className="w-3.5 h-3.5" /> With Photo
          </button>

          {user.can_edit && (
            <button
              onClick={() => setShowCreate(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-forest-600 text-white text-sm font-medium hover:bg-forest-700 shadow-sm"
            >
              <Plus className="w-4 h-4" /> Add Person
            </button>
          )}
        </div>
      </div>

      {/* Surname filter chips */}
      {stats && stats.top_surnames.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-stone-500 mr-1">Surnames:</span>
          <button
            onClick={() => setSurname('')}
            className={`text-xs px-2.5 py-1 rounded-full border ${
              !surname
                ? 'bg-ink text-white border-ink'
                : 'bg-white text-stone-600 border-stoneborder hover:border-stone-400'
            }`}
          >
            All ({stats.persons})
          </button>
          {stats.top_surnames.slice(0, 12).map((s) => (
            <button
              key={s.surname}
              onClick={() => setSurname(surname === s.surname ? '' : s.surname)}
              className={`text-xs px-2.5 py-1 rounded-full border ${
                surname === s.surname
                  ? 'bg-forest-600 text-white border-forest-600'
                  : 'bg-white text-stone-700 border-stoneborder hover:border-forest-600'
              }`}
            >
              {s.surname} <span className="opacity-70">({s.count})</span>
            </button>
          ))}
        </div>
      )}

      {/* Results count */}
      <div className="text-xs text-stone-500">
        {loading ? 'Searching…' : `Showing ${items.length} of ${total} people`}
      </div>

      {/* People grid */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {items.map((p) => {
          const span = formatLifespan(p);
          return (
            <div
              key={p.id}
              onClick={() => onSelectPerson(p.id)}
              className="group bg-white rounded-xl border border-stoneborder hover:border-forest-600 p-3.5 flex items-center gap-3 cursor-pointer shadow-sm hover:shadow transition"
            >
              <Avatar person={p} size="md" />
              <div className="min-w-0 flex-1">
                <div className="font-serif font-semibold text-ink truncate">{p.full_name}</div>
                <div className="text-xs text-stone-500 truncate">
                  {span || 'Dates unknown'}
                  {p.birth_place ? ` · ${p.birth_place.split(',')[0]}` : ''}
                </div>
              </div>
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onFocusInTree(p.id);
                }}
                title="View in Tree"
                className="opacity-0 group-hover:opacity-100 p-1.5 rounded-lg bg-forest-50 text-forest-700 hover:bg-forest-100 transition"
              >
                <Focus className="w-4 h-4" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Create Person Modal */}
      {showCreate && (
        <div className="fixed inset-0 z-50 bg-black/40 flex items-center justify-center p-4">
          <form
            onSubmit={handleCreate}
            className="bg-white rounded-2xl border border-stoneborder shadow-xl max-w-md w-full p-6 space-y-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="font-serif text-xl font-bold">Add New Person</h3>
              <button type="button" onClick={() => setShowCreate(false)} className="text-stone-500 hover:text-ink">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <input
                required
                placeholder="Given name"
                value={form.given_name}
                onChange={(e) => setForm({ ...form, given_name: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <input
                placeholder="Middle name"
                value={form.middle_name}
                onChange={(e) => setForm({ ...form, middle_name: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <input
                placeholder="Surname"
                value={form.surname}
                onChange={(e) => setForm({ ...form, surname: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <select
                value={form.sex}
                onChange={(e) => setForm({ ...form, sex: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
              >
                <option value="U">Sex: Unknown</option>
                <option value="M">Male</option>
                <option value="F">Female</option>
                <option value="X">Other</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <input
                placeholder="Birth date (e.g. 1954)"
                value={form.birth_date}
                onChange={(e) => setForm({ ...form, birth_date: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <input
                placeholder="Birth place"
                value={form.birth_place}
                onChange={(e) => setForm({ ...form, birth_place: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <input
                placeholder="Death date (optional)"
                value={form.death_date}
                onChange={(e) => setForm({ ...form, death_date: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
              <input
                placeholder="Death place (optional)"
                value={form.death_place}
                onChange={(e) => setForm({ ...form, death_place: e.target.value })}
                className="text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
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
