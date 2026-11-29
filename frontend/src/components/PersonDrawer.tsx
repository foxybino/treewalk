import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Calendar,
  ChevronLeft,
  ChevronRight,
  Download,
  Edit3,
  ExternalLink,
  FileText,
  Focus,
  Link2,
  MapPin,
  Plus,
  ShieldAlert,
  Trash2,
  Upload,
  UserPlus,
  Users,
  X,
} from 'lucide-react';
import {
  api,
  EVENT_LABELS,
  FAMILY_EVENT_LABELS,
  formatLifespan,
  PERSON_EVENT_LABELS,
  SINGLETON_EVENTS,
} from '../api';
import type { AuthUser, PersonDetail, PersonSummary, RemovalImpact } from '../types';
import { Avatar } from './Avatar';

interface Props {
  personId: string | null;
  user: AuthUser;
  onClose: () => void;
  onSelectPerson: (id: string) => void;
  onFocusInTree: (id: string) => void;
  onMutated: () => void;
}

export function PersonDrawer({
  personId,
  user,
  onClose,
  onSelectPerson,
  onFocusInTree,
  onMutated,
}: Props) {
  const [person, setPerson] = useState<PersonDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Inline edit state
  const [editing, setEditing] = useState(false);
  const [editForm, setEditForm] = useState({
    given_name: '',
    middle_name: '',
    surname: '',
    sex: 'U',
    is_living: false,
    bio: '',
    familysearch_id: '',
  });

  // Add / Edit event form
  const [showEventForm, setShowEventForm] = useState(false);
  const [eventForm, setEventForm] = useState({
    event_type: 'RESI',
    date_raw: '',
    place: '',
    description: '',
    value: '',
    cause: '',
  });
  const [editingEventId, setEditingEventId] = useState<string | null>(null);
  const [editEventForm, setEditEventForm] = useState({
    event_type: 'BIRT',
    date_raw: '',
    place: '',
    description: '',
    value: '',
    cause: '',
  });

  // Add family event (Marriage / Divorce / Engagement) on a specific spouse family
  const [famEventFamilyId, setFamEventFamilyId] = useState<string | null>(null);
  const [famEventForm, setFamEventForm] = useState({
    event_type: 'MARR',
    date_raw: '',
    place: '',
    description: '',
  });

  // Add note
  const [noteText, setNoteText] = useState('');

  // Add link
  const [showLinkForm, setShowLinkForm] = useState(false);
  const [linkForm, setLinkForm] = useState({
    url: '',
    title: '',
    link_type: 'Web Home',
  });

  // Lightbox state (index into person's file-backed media)
  const [lightboxIdx, setLightboxIdx] = useState<number | null>(null);

  // Removal impact confirmation modal
  const [pendingRemoval, setPendingRemoval] = useState<{
    title: string;
    description: string;
    confirmLabel: string;
    impact: RemovalImpact;
    onConfirm: () => Promise<void>;
  } | null>(null);
  const [removing, setRemoving] = useState(false);

  // Add relative modal
  const [relModal, setRelModal] = useState<'parent' | 'spouse' | 'child' | null>(null);
  const [relMode, setRelMode] = useState<'new' | 'existing'>('new');
  const [relSearch, setRelSearch] = useState('');
  const [relResults, setRelResults] = useState<PersonSummary[]>([]);
  const [newRel, setNewRel] = useState({
    given_name: '',
    surname: '',
    sex: 'U',
    birth_date: '',
    birth_place: '',
  });

  const loadPerson = async (id: string) => {
    setLoading(true);
    setError('');
    try {
      const data = await api.getPerson(id);
      setPerson(data);
      setEditForm({
        given_name: data.given_name,
        middle_name: data.middle_name,
        surname: data.surname,
        sex: data.sex,
        is_living: data.is_living,
        bio: data.bio,
        familysearch_id: data.familysearch_id,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load person');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (personId) {
      setEditing(false);
      setShowEventForm(false);
      setShowLinkForm(false);
      setLightboxIdx(null);
      setRelModal(null);
      loadPerson(personId);
    } else {
      setPerson(null);
      setLightboxIdx(null);
    }
  }, [personId]);

  const fileMedia = (person?.media || []).filter((m) => m.file_url);

  useEffect(() => {
    if (lightboxIdx === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setLightboxIdx(null);
      else if (e.key === 'ArrowRight' && fileMedia.length > 1) {
        setLightboxIdx((i) => (i === null ? null : (i + 1) % fileMedia.length));
      } else if (e.key === 'ArrowLeft' && fileMedia.length > 1) {
        setLightboxIdx((i) => (i === null ? null : (i - 1 + fileMedia.length) % fileMedia.length));
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [lightboxIdx, fileMedia.length]);

  useEffect(() => {
    if (!relModal || relMode !== 'existing') return;
    const t = setTimeout(() => {
      api.listPersons({ q: relSearch, limit: 15 }).then((r) => setRelResults(r.items)).catch(() => {});
    }, 180);
    return () => clearTimeout(t);
  }, [relModal, relMode, relSearch]);

  if (!personId) return null;

  const saveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!person) return;
    try {
      const updated = await api.updatePerson(person.id, editForm);
      setPerson(updated);
      setEditing(false);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update');
    }
  };

  const handleAddEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!person) return;
    setError('');
    try {
      await api.addEvent(person.id, eventForm);
      setEventForm({ event_type: 'RESI', date_raw: '', place: '', description: '', value: '', cause: '' });
      setShowEventForm(false);
      await loadPerson(person.id);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add event');
    }
  };

  const handleAddFamilyEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!person || !famEventFamilyId) return;
    setError('');
    try {
      await api.addFamilyEvent(famEventFamilyId, famEventForm);
      setFamEventForm({ event_type: 'MARR', date_raw: '', place: '', description: '' });
      setFamEventFamilyId(null);
      await loadPerson(person.id);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add family event');
    }
  };

  const startEditEvent = (ev: PersonDetail['events'][number]) => {
    setEditingEventId(ev.id);
    setEditEventForm({
      event_type: ev.event_type,
      date_raw: ev.date_raw || '',
      place: ev.place || '',
      description: ev.description || '',
      value: ev.value || '',
      cause: ev.cause || '',
    });
  };

  const handleSaveEventEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!person || !editingEventId) return;
    setError('');
    try {
      await api.updateEvent(editingEventId, editEventForm);
      setEditingEventId(null);
      await loadPerson(person.id);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update event');
    }
  };

  const handleDeleteEvent = async (eventId: string) => {
    if (!person) return;
    await api.deleteEvent(eventId);
    await loadPerson(person.id);
    onMutated();
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!person || !noteText.trim()) return;
    await api.addNote(person.id, noteText.trim());
    setNoteText('');
    await loadPerson(person.id);
  };

  const handleDeleteNote = async (noteId: string) => {
    if (!person) return;
    await api.deleteNote(noteId);
    await loadPerson(person.id);
  };

  const handleAddLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!person || !linkForm.url.trim()) return;
    setError('');
    try {
      let url = linkForm.url.trim();
      if (!/^https?:\/\//i.test(url)) {
        url = `https://${url}`;
      }
      await api.addLink(person.id, {
        url,
        title: linkForm.title.trim(),
        link_type: linkForm.link_type,
      });
      setLinkForm({ url: '', title: '', link_type: 'Web Home' });
      setShowLinkForm(false);
      await loadPerson(person.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add link');
    }
  };

  const handleDeleteLink = async (linkId: string) => {
    if (!person) return;
    await api.deleteLink(linkId);
    await loadPerson(person.id);
  };

  const handlePhotoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!person || !e.target.files?.[0]) return;
    try {
      await api.uploadPhoto(person.id, e.target.files[0]);
      await loadPerson(person.id);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    }
  };

  const handleAddRelative = async (existingId?: string) => {
    if (!person || !relModal) return;
    try {
      await api.addRelative(person.id, {
        relation: relModal,
        ...(existingId ? { existing_person_id: existingId } : { new_person: newRel }),
      });
      setRelModal(null);
      setNewRel({ given_name: '', surname: '', sex: 'U', birth_date: '', birth_place: '' });
      await loadPerson(person.id);
      onMutated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add relative');
    }
  };

  const openRemovalModal = async (
    fetchImpact: () => Promise<RemovalImpact>,
    opts: {
      title: string;
      description: string;
      confirmLabel: string;
      onConfirm: () => Promise<void>;
    },
  ) => {
    setError('');
    try {
      const impact = await fetchImpact();
      setPendingRemoval({ ...opts, impact });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to analyze removal impact');
    }
  };

  const handleDeletePerson = async () => {
    if (!person) return;
    await openRemovalModal(() => api.personDeleteImpact(person.id), {
      title: `Delete ${person.full_name}?`,
      description:
        'This permanently deletes this person, their personal events, notes, and links from the family tree.',
      confirmLabel: 'Delete Person',
      onConfirm: async () => {
        await api.deletePerson(person.id);
        onMutated();
        onClose();
      },
    });
  };

  return (
    <div className="fixed inset-y-0 right-0 z-40 w-full sm:max-w-lg bg-white border-l border-stoneborder shadow-2xl flex flex-col h-[100dvh]">
      {/* Header */}
      <div className="flex items-center justify-between px-4 sm:px-5 py-3.5 border-b border-stoneborder bg-parchment/70 shrink-0">
        <div className="flex items-center gap-2">
          <button
            onClick={() => person && onFocusInTree(person.id)}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-2 sm:py-1.5 rounded-lg bg-forest-50 text-forest-700 hover:bg-forest-100"
          >
            <Focus className="w-3.5 h-3.5" /> Center in Tree
          </button>
          {user.can_edit && person && (
            <button
              onClick={() => setEditing((v) => !v)}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-2 sm:py-1.5 rounded-lg border border-stoneborder bg-white hover:bg-stone-50 text-ink"
            >
              <Edit3 className="w-3.5 h-3.5" /> {editing ? 'Cancel' : 'Edit'}
            </button>
          )}
        </div>
        <button onClick={onClose} className="p-2 rounded-lg hover:bg-stone-200/70 text-stone-600" aria-label="Close">
          <X className="w-5 h-5" />
        </button>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto px-4 sm:px-5 py-5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] space-y-6">
        {loading && <div className="text-sm text-stone-500">Loading profile…</div>}
        {error && (
          <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-red-700 text-sm">
            {error}
          </div>
        )}

        {person && !editing && (
          <>
            {/* Hero */}
            <div className="flex items-start gap-4">
              <div className="relative group">
                {fileMedia.length > 0 && person.photo_url ? (
                  <button
                    type="button"
                    onClick={() => setLightboxIdx(0)}
                    className="block rounded-full focus:outline-none focus:ring-2 focus:ring-forest-600/40"
                    title="View full photo"
                  >
                    <Avatar person={person} size="lg" />
                  </button>
                ) : (
                  <Avatar person={person} size="lg" />
                )}
                {user.can_edit && (
                  <label className="absolute -bottom-1 -right-1 w-7 h-7 rounded-full bg-forest-600 text-white flex items-center justify-center shadow cursor-pointer hover:bg-forest-700" title="Upload photo">
                    <Upload className="w-3.5 h-3.5" />
                    <input type="file" accept="image/*" className="hidden" onChange={handlePhotoUpload} />
                  </label>
                )}
              </div>
              <div className="min-w-0 flex-1">
                <h2 className="font-serif text-2xl font-bold text-ink leading-tight">
                  {person.full_name}
                </h2>
                {formatLifespan(person) && (
                  <p className="text-sm text-stone-600 mt-1">{formatLifespan(person)}</p>
                )}
                {person.alternate_names.length > 0 && (
                  <p className="text-xs text-stone-500 mt-1">
                    Also known as: {person.alternate_names.map((a) => `${a.full_name} (${a.name_type})`).join(', ')}
                  </p>
                )}
                <div className="flex flex-wrap gap-1.5 mt-2">
                  {person.familysearch_id && (
                    <span className="text-[11px] px-2 py-0.5 rounded-full bg-stone-100 text-stone-600 border border-stoneborder">
                      FS: {person.familysearch_id}
                    </span>
                  )}
                  {person.labels.map((l) => (
                    <span
                      key={l.id}
                      className="text-[11px] px-2 py-0.5 rounded-full font-medium text-white"
                      style={{ backgroundColor: l.color }}
                    >
                      {l.name}
                    </span>
                  ))}
                </div>
              </div>
            </div>

            {person.bio && (
              <p className="text-sm text-stone-700 leading-relaxed bg-parchment rounded-xl p-3.5 border border-stoneborder">
                {person.bio}
              </p>
            )}

            {/* Family Connections */}
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-500 flex items-center gap-1.5">
                  <Users className="w-3.5 h-3.5" /> Family
                </h3>
                {user.can_edit && (
                  <div className="flex flex-wrap gap-1.5">
                    {(['parent', 'spouse', 'child'] as const).map((r) => (
                      <button
                        key={r}
                        onClick={() => {
                          setRelModal(relModal === r ? null : r);
                          setRelMode('new');
                          setNewRel({
                            given_name: '',
                            surname: r === 'spouse' ? '' : person.surname,
                            sex: 'U',
                            birth_date: '',
                            birth_place: '',
                          });
                        }}
                        className={`inline-flex items-center gap-1 text-xs px-2.5 py-1.5 sm:py-1 rounded-md font-medium capitalize transition ${
                          relModal === r
                            ? 'bg-forest-600 text-white'
                            : 'bg-forest-50 text-forest-700 hover:bg-forest-100'
                        }`}
                      >
                        <UserPlus className="w-3 h-3" /> {r}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Inline Quick Add Relative Modal right beneath the buttons */}
              {relModal && (
                <div className="p-4 rounded-xl border-2 border-forest-600/35 bg-forest-50/50 space-y-3 shadow-sm">
                  <div className="flex items-center justify-between">
                    <h4 className="font-serif font-semibold text-base capitalize">
                      Add {relModal} for {person.given_name || person.full_name}
                    </h4>
                    <button onClick={() => setRelModal(null)} className="p-1 text-stone-500 hover:text-ink">
                      <X className="w-4 h-4" />
                    </button>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setRelMode('new')}
                      className={`flex-1 text-xs py-2 sm:py-1.5 rounded-lg font-medium ${relMode === 'new' ? 'bg-forest-600 text-white' : 'bg-white border border-stoneborder'}`}
                    >
                      Create New Person
                    </button>
                    <button
                      onClick={() => setRelMode('existing')}
                      className={`flex-1 text-xs py-2 sm:py-1.5 rounded-lg font-medium ${relMode === 'existing' ? 'bg-forest-600 text-white' : 'bg-white border border-stoneborder'}`}
                    >
                      Link Existing Person
                    </button>
                  </div>

                  {relMode === 'new' ? (
                    <div className="space-y-2.5">
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <input
                          placeholder="Given name"
                          value={newRel.given_name}
                          onChange={(e) => setNewRel({ ...newRel, given_name: e.target.value })}
                          className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
                        />
                        <input
                          placeholder="Surname"
                          value={newRel.surname}
                          onChange={(e) => setNewRel({ ...newRel, surname: e.target.value })}
                          className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
                        />
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <select
                          value={newRel.sex}
                          onChange={(e) => setNewRel({ ...newRel, sex: e.target.value })}
                          className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
                        >
                          <option value="U">Sex: Unknown</option>
                          <option value="M">Male</option>
                          <option value="F">Female</option>
                        </select>
                        <input
                          placeholder="Birth date (optional)"
                          value={newRel.birth_date}
                          onChange={(e) => setNewRel({ ...newRel, birth_date: e.target.value })}
                          className="text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
                        />
                      </div>
                      <button
                        onClick={() => handleAddRelative()}
                        className="w-full py-2.5 sm:py-2 rounded-lg bg-forest-600 text-white text-sm font-medium hover:bg-forest-700"
                      >
                        Create &amp; Link {relModal}
                      </button>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <input
                        placeholder="Search people by name…"
                        value={relSearch}
                        onChange={(e) => setRelSearch(e.target.value)}
                        className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
                      />
                      <div className="max-h-44 overflow-y-auto space-y-1">
                        {relResults
                          .filter((p) => p.id !== person.id)
                          .map((p) => (
                            <button
                              key={p.id}
                              onClick={() => handleAddRelative(p.id)}
                              className="w-full flex items-center gap-2 p-2.5 sm:p-2 rounded-lg bg-white border border-stoneborder hover:border-forest-600 text-left text-xs"
                            >
                              <Avatar person={p} size="sm" />
                              <div>
                                <div className="font-semibold text-ink">{p.full_name}</div>
                                <div className="text-stone-500">{formatLifespan(p)}</div>
                              </div>
                            </button>
                          ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Parents & Siblings */}
              {person.parent_families.map((pf) => (
                <div key={pf.family_id} className="rounded-xl border border-stoneborder p-3 space-y-2 bg-parchment/40">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-stone-500">Parents</span>
                    {user.can_edit && (
                      <button
                        type="button"
                        onClick={() => {
                          const parentNames = pf.parents.map((p) => p.full_name).join(' & ');
                          const label = parentNames ? ` (${parentNames})` : '';
                          void openRemovalModal(
                            () => api.familyChildUnlinkImpact(pf.family_id, person.id),
                            {
                              title: 'Unlink from parent family?',
                              description: `Unlink ${person.full_name} from this parent family${label}. No people will be deleted.`,
                              confirmLabel: 'Unlink Parents',
                              onConfirm: async () => {
                                await api.removeFamilyChild(pf.family_id, person.id);
                                await loadPerson(person.id);
                                onMutated();
                              },
                            },
                          );
                        }}
                        className="p-1 text-stone-400 hover:text-red-600 rounded"
                        title="Unlink from these parents"
                        aria-label="Unlink from these parents"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {pf.parents.map((p) => (
                      <button
                        key={p.id}
                        onClick={() => onSelectPerson(p.id)}
                        className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-white border border-stoneborder hover:border-forest-600 text-left"
                      >
                        <Avatar person={p} size="sm" />
                        <div>
                          <div className="text-xs font-semibold text-ink">{p.full_name}</div>
                          <div className="text-[11px] text-stone-500">{formatLifespan(p)}</div>
                        </div>
                      </button>
                    ))}
                  </div>
                  {pf.siblings.length > 0 && (
                    <div className="pt-1">
                      <div className="text-xs font-semibold text-stone-500 mb-1.5">Siblings</div>
                      <div className="flex flex-wrap gap-1.5">
                        {pf.siblings.map((s) => (
                          <button
                            key={s.id}
                            onClick={() => onSelectPerson(s.id)}
                            className="text-xs px-2.5 py-1 rounded-full bg-white border border-stoneborder hover:border-forest-600 text-ink"
                          >
                            {s.full_name}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}

              {/* Spouses & Children */}
              {person.spouse_families.map((sf) => (
                <div key={sf.family_id} className="rounded-xl border border-stoneborder p-3 space-y-2 bg-parchment/40">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-stone-500 capitalize">
                      {sf.relationship_type === 'divorced' ? 'Former Spouse' : 'Spouse & Children'}
                    </span>
                    <div className="flex items-center gap-2">
                      {sf.events.find((e) => e.event_type === 'MARR')?.date_raw && (
                        <span className="text-[11px] text-stone-500">
                          m. {sf.events.find((e) => e.event_type === 'MARR')?.date_raw}
                        </span>
                      )}
                      {user.can_edit && (
                        <>
                          <button
                            type="button"
                            onClick={() =>
                              setFamEventFamilyId(
                                famEventFamilyId === sf.family_id ? null : sf.family_id,
                              )
                            }
                            className="text-[11px] font-medium text-forest-700 hover:underline"
                          >
                            + Marriage / Divorce
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const spouseLabel = sf.spouse ? ` with ${sf.spouse.full_name}` : '';
                              void openRemovalModal(() => api.familyDeleteImpact(sf.family_id), {
                                title: 'Remove family connection?',
                                description: `Remove this family connection${spouseLabel}. The individual people will not be deleted.`,
                                confirmLabel: 'Remove Family',
                                onConfirm: async () => {
                                  await api.deleteFamily(sf.family_id);
                                  if (famEventFamilyId === sf.family_id) {
                                    setFamEventFamilyId(null);
                                  }
                                  await loadPerson(person.id);
                                  onMutated();
                                },
                              });
                            }}
                            className="p-1 text-stone-400 hover:text-red-600 rounded"
                            title="Remove family connection"
                            aria-label="Remove family connection"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                  {famEventFamilyId === sf.family_id && (
                    <form
                      onSubmit={handleAddFamilyEvent}
                      className="p-2.5 rounded-lg bg-white border border-forest-600/30 space-y-2"
                    >
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <select
                          value={famEventForm.event_type}
                          onChange={(e) =>
                            setFamEventForm({ ...famEventForm, event_type: e.target.value })
                          }
                          className="text-base sm:text-xs border border-stoneborder rounded-lg px-2 py-1.5 bg-white"
                        >
                          {Object.entries(FAMILY_EVENT_LABELS).map(([k, v]) => (
                            <option key={k} value={k}>
                              {v}
                            </option>
                          ))}
                        </select>
                        <input
                          type="text"
                          placeholder="Date (e.g. 2 May 2009)"
                          value={famEventForm.date_raw}
                          onChange={(e) =>
                            setFamEventForm({ ...famEventForm, date_raw: e.target.value })
                          }
                          className="text-base sm:text-xs border border-stoneborder rounded-lg px-2 py-1.5 bg-white"
                        />
                      </div>
                      <input
                        type="text"
                        placeholder="Place (optional)"
                        value={famEventForm.place}
                        onChange={(e) =>
                          setFamEventForm({ ...famEventForm, place: e.target.value })
                        }
                        className="w-full text-base sm:text-xs border border-stoneborder rounded-lg px-2 py-1.5 bg-white"
                      />
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setFamEventFamilyId(null)}
                          className="text-xs px-2.5 py-1 rounded border border-stoneborder"
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          className="text-xs px-2.5 py-1 rounded bg-forest-600 text-white font-medium hover:bg-forest-700"
                        >
                          Save
                        </button>
                      </div>
                    </form>
                  )}
                  {sf.spouse && (
                    <button
                      onClick={() => onSelectPerson(sf.spouse!.id)}
                      className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg bg-white border border-stoneborder hover:border-forest-600 text-left w-full"
                    >
                      <Avatar person={sf.spouse} size="sm" />
                      <div>
                        <div className="text-xs font-semibold text-ink">{sf.spouse.full_name}</div>
                        <div className="text-[11px] text-stone-500">{formatLifespan(sf.spouse)}</div>
                      </div>
                    </button>
                  )}
                  {sf.children.length > 0 && (
                    <div className="pt-1">
                      <div className="text-xs font-semibold text-stone-500 mb-1.5">Children</div>
                      <div className="space-y-1.5">
                        {sf.children.map((c) => (
                          <div key={c.id} className="flex items-center justify-between bg-white rounded-lg border border-stoneborder px-2.5 py-1.5">
                            <button
                              onClick={() => onSelectPerson(c.id)}
                              className="flex items-center gap-2 text-left flex-1 min-w-0"
                            >
                              <Avatar person={c} size="sm" />
                              <div className="truncate">
                                <div className="text-xs font-semibold text-ink truncate">{c.full_name}</div>
                                <div className="text-[11px] text-stone-500">{formatLifespan(c)}</div>
                              </div>
                            </button>
                            {user.can_edit && (
                              <button
                                type="button"
                                onClick={() => {
                                  void openRemovalModal(
                                    () => api.familyChildUnlinkImpact(sf.family_id, c.id),
                                    {
                                      title: `Unlink ${c.full_name}?`,
                                      description: `Remove ${c.full_name} as a child from this family connection. ${c.full_name} will not be deleted.`,
                                      confirmLabel: 'Unlink Child',
                                      onConfirm: async () => {
                                        await api.removeFamilyChild(sf.family_id, c.id);
                                        await loadPerson(person.id);
                                        onMutated();
                                      },
                                    },
                                  );
                                }}
                                className="p-1 text-stone-400 hover:text-red-600"
                                title="Unlink child"
                                aria-label={`Unlink ${c.full_name}`}
                              >
                                <X className="w-3.5 h-3.5" />
                              </button>
                            )}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </section>

            {/* Life Timeline (person events + shared spouse family events) */}
            {(() => {
              const existingSingletons = new Set(
                person.events
                  .filter((e) => SINGLETON_EVENTS.has(e.event_type))
                  .map((e) => e.event_type),
              );
              const combinedEvents = [
                ...person.events.map((ev) => ({ ...ev, _spouseName: '' })),
                ...person.spouse_families.flatMap((sf) =>
                  sf.events.map((ev) => ({
                    ...ev,
                    _spouseName: sf.spouse?.full_name || '',
                  })),
                ),
              ].sort((a, b) => {
                if (!a.date_sort && !b.date_sort) return 0;
                if (!a.date_sort) return 1;
                if (!b.date_sort) return -1;
                return a.date_sort.localeCompare(b.date_sort);
              });

              return (
            <section className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-500 flex items-center gap-1.5">
                  <Calendar className="w-3.5 h-3.5" /> Life Events
                </h3>
                {user.can_edit && (
                  <button
                    onClick={() => {
                      if (!showEventForm) {
                        const firstAllowed =
                          Object.keys(PERSON_EVENT_LABELS).find((k) => !existingSingletons.has(k)) ||
                          'RESI';
                        setEventForm({
                          event_type: firstAllowed,
                          date_raw: '',
                          place: '',
                          description: '',
                          value: '',
                          cause: '',
                        });
                      }
                      setShowEventForm((v) => !v);
                    }}
                    className="inline-flex items-center gap-1 text-xs font-medium text-forest-700 hover:underline"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add Event
                  </button>
                )}
              </div>

              {showEventForm && (
                <form onSubmit={handleAddEvent} className="p-3 rounded-xl bg-parchment border border-stoneborder space-y-2">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <select
                      value={eventForm.event_type}
                      onChange={(e) => setEventForm({ ...eventForm, event_type: e.target.value })}
                      className="text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                    >
                      {Object.entries(PERSON_EVENT_LABELS).map(([k, v]) => {
                        const blocked = existingSingletons.has(k);
                        return (
                          <option key={k} value={k} disabled={blocked}>
                            {blocked ? `${v} (already recorded)` : v}
                          </option>
                        );
                      })}
                    </select>
                    <input
                      type="text"
                      placeholder="Date (e.g. 14 May 1952)"
                      value={eventForm.date_raw}
                      onChange={(e) => setEventForm({ ...eventForm, date_raw: e.target.value })}
                      className="text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                    />
                  </div>
                  {eventForm.event_type === 'EVEN' && (
                    <input
                      required
                      type="text"
                      placeholder="Custom event label (e.g. Military Service, Naturalization)"
                      value={eventForm.value}
                      onChange={(e) => setEventForm({ ...eventForm, value: e.target.value })}
                      className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                    />
                  )}
                  <input
                    type="text"
                    placeholder="Place (e.g. Bergen, New Jersey, USA)"
                    value={eventForm.place}
                    onChange={(e) => setEventForm({ ...eventForm, place: e.target.value })}
                    className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                  />
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setShowEventForm(false)}
                      className="text-xs px-3 py-1.5 rounded-lg border border-stoneborder"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="text-xs px-3 py-1.5 rounded-lg bg-forest-600 text-white font-medium hover:bg-forest-700"
                    >
                      Save Event
                    </button>
                  </div>
                </form>
              )}

              <div className="space-y-2">
                {combinedEvents.length === 0 && (
                  <p className="text-xs text-stone-400">No recorded events yet.</p>
                )}
                {combinedEvents.map((ev) => {
                  const isFamilyEvent = Boolean(ev.family_id);
                  const typeOptions = isFamilyEvent ? FAMILY_EVENT_LABELS : PERSON_EVENT_LABELS;
                  const eventHeading =
                    ev.event_type === 'EVEN' && ev.value
                      ? ev.value
                      : EVENT_LABELS[ev.event_type] || ev.event_type;
                  return editingEventId === ev.id ? (
                    <form
                      key={ev.id}
                      onSubmit={handleSaveEventEdit}
                      className="p-3 rounded-xl bg-parchment border-2 border-forest-600/35 space-y-2"
                    >
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <select
                          value={editEventForm.event_type}
                          onChange={(e) =>
                            setEditEventForm({ ...editEventForm, event_type: e.target.value })
                          }
                          className="text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                        >
                          {Object.entries(typeOptions).map(([k, v]) => {
                            const blocked =
                              !isFamilyEvent && k !== ev.event_type && existingSingletons.has(k);
                            return (
                              <option key={k} value={k} disabled={blocked}>
                                {blocked ? `${v} (already recorded)` : v}
                              </option>
                            );
                          })}
                        </select>
                        <input
                          type="text"
                          placeholder="Date (e.g. 14 May 1952)"
                          value={editEventForm.date_raw}
                          onChange={(e) =>
                            setEditEventForm({ ...editEventForm, date_raw: e.target.value })
                          }
                          className="text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                        />
                      </div>
                      {editEventForm.event_type === 'EVEN' && (
                        <input
                          required
                          type="text"
                          placeholder="Custom event label"
                          value={editEventForm.value}
                          onChange={(e) =>
                            setEditEventForm({ ...editEventForm, value: e.target.value })
                          }
                          className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                        />
                      )}
                      <input
                        type="text"
                        placeholder="Place (e.g. Bergen, New Jersey, USA)"
                        value={editEventForm.place}
                        onChange={(e) =>
                          setEditEventForm({ ...editEventForm, place: e.target.value })
                        }
                        className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                      />
                      <input
                        type="text"
                        placeholder="Details / description (optional)"
                        value={editEventForm.description}
                        onChange={(e) =>
                          setEditEventForm({ ...editEventForm, description: e.target.value })
                        }
                        className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                      />
                      {editEventForm.event_type === 'DEAT' && (
                        <input
                          type="text"
                          placeholder="Cause of death (optional)"
                          value={editEventForm.cause}
                          onChange={(e) =>
                            setEditEventForm({ ...editEventForm, cause: e.target.value })
                          }
                          className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                        />
                      )}
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => setEditingEventId(null)}
                          className="text-xs px-3 py-1.5 rounded-lg border border-stoneborder bg-white"
                        >
                          Cancel
                        </button>
                        <button
                          type="submit"
                          className="text-xs px-3 py-1.5 rounded-lg bg-forest-600 text-white font-medium hover:bg-forest-700"
                        >
                          Save Event
                        </button>
                      </div>
                    </form>
                  ) : (
                    <div
                      key={ev.id}
                      className="flex items-start justify-between gap-2 p-3 rounded-xl border border-stoneborder bg-white"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-semibold text-forest-700">
                          {eventHeading}
                          {ev._spouseName && (
                            <span className="text-stone-500 font-normal"> (with {ev._spouseName})</span>
                          )}
                          {ev.date_raw && <span className="text-ink font-normal"> · {ev.date_raw}</span>}
                        </div>
                        {ev.place && (
                          <div className="text-xs text-stone-500 flex items-center gap-1 mt-0.5">
                            <MapPin className="w-3 h-3 shrink-0" /> {ev.place}
                          </div>
                        )}
                        {(ev.description || (ev.event_type !== 'EVEN' && ev.value) || ev.cause) && (
                          <div className="text-xs text-stone-600 mt-1">
                            {[
                              ev.description,
                              ev.event_type !== 'EVEN' ? ev.value : '',
                              ev.cause ? `Cause: ${ev.cause}` : '',
                            ]
                              .filter(Boolean)
                              .join(' · ')}
                          </div>
                        )}
                      </div>
                      {user.can_edit && (
                        <div className="flex items-center gap-1 shrink-0">
                          <button
                            onClick={() => startEditEvent(ev)}
                            className="p-1 text-stone-400 hover:text-forest-700"
                            title="Edit event"
                          >
                            <Edit3 className="w-3.5 h-3.5" />
                          </button>
                          <button
                            onClick={() => handleDeleteEvent(ev.id)}
                            className="p-1 text-stone-400 hover:text-red-600"
                            title="Delete event"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
              );
            })()}

            {/* Media Gallery */}
            {fileMedia.length > 0 && (
              <section className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-500">
                  Photos &amp; Media ({fileMedia.length})
                </h3>
                <div className="grid grid-cols-3 gap-2">
                  {fileMedia.map((m, idx) => {
                    const isPdf = m.mime_type === 'application/pdf' || m.filename.toLowerCase().endsWith('.pdf');
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => setLightboxIdx(idx)}
                        className="group relative block aspect-square rounded-lg overflow-hidden border border-stoneborder bg-stone-100 focus:outline-none focus:ring-2 focus:ring-forest-600/40"
                        title={m.title || 'View media'}
                      >
                        {isPdf ? (
                          <div className="w-full h-full flex flex-col items-center justify-center p-2 text-stone-600">
                            <FileText className="w-7 h-7 text-forest-600 mb-1" />
                            <span className="text-[10px] font-medium line-clamp-2 text-center">
                              {m.title || 'PDF Document'}
                            </span>
                          </div>
                        ) : (
                          <img
                            src={m.file_url!}
                            alt={m.title}
                            className="w-full h-full object-cover group-hover:scale-105 transition-transform"
                          />
                        )}
                      </button>
                    );
                  })}
                </div>
              </section>
            )}

            {/* Links / URIs */}
            <section className="space-y-2.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-500 flex items-center gap-1.5">
                  <Link2 className="w-3.5 h-3.5" /> Links
                </h3>
                {user.can_edit && (
                  <button
                    onClick={() => setShowLinkForm((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs font-medium text-forest-700 hover:underline"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add Link
                  </button>
                )}
              </div>

              {showLinkForm && (
                <form onSubmit={handleAddLink} className="p-3 rounded-xl bg-parchment border border-stoneborder space-y-2">
                  <input
                    required
                    type="text"
                    placeholder="URL (e.g. https://findagrave.com/...)"
                    value={linkForm.url}
                    onChange={(e) => setLinkForm({ ...linkForm, url: e.target.value })}
                    className="w-full text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                  />
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    <input
                      type="text"
                      placeholder="Label (optional)"
                      value={linkForm.title}
                      onChange={(e) => setLinkForm({ ...linkForm, title: e.target.value })}
                      className="text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                    />
                    <select
                      value={linkForm.link_type}
                      onChange={(e) => setLinkForm({ ...linkForm, link_type: e.target.value })}
                      className="text-base sm:text-sm border border-stoneborder rounded-lg px-2.5 py-1.5 bg-white"
                    >
                      <option value="Web Home">Web Page</option>
                      <option value="FamilySearch">FamilySearch</option>
                      <option value="Find a Grave">Find a Grave</option>
                      <option value="Obituary">Obituary</option>
                      <option value="Wikipedia">Wikipedia</option>
                      <option value="Photo Album">Photo Album</option>
                      <option value="Social">Social</option>
                    </select>
                  </div>
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setShowLinkForm(false)}
                      className="text-xs px-3 py-1.5 rounded-lg border border-stoneborder"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="text-xs px-3 py-1.5 rounded-lg bg-forest-600 text-white font-medium hover:bg-forest-700"
                    >
                      Save Link
                    </button>
                  </div>
                </form>
              )}

              <div className="space-y-1.5">
                {(!person.links || person.links.length === 0) && (
                  <p className="text-xs text-stone-400">No links attached yet.</p>
                )}
                {(person.links || []).map((lnk) => (
                  <div
                    key={lnk.id}
                    className="flex items-center justify-between gap-2 p-2.5 rounded-xl border border-stoneborder bg-white"
                  >
                    <a
                      href={lnk.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="flex items-center gap-2 min-w-0 flex-1 group"
                    >
                      <ExternalLink className="w-3.5 h-3.5 text-forest-600 shrink-0" />
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-forest-700 group-hover:underline truncate">
                          {lnk.title || lnk.url}
                        </div>
                        <div className="text-[11px] text-stone-400 truncate">
                          {lnk.link_type !== 'Web Home' ? `${lnk.link_type} · ` : ''}
                          {lnk.url}
                        </div>
                      </div>
                    </a>
                    {user.can_edit && (
                      <button
                        onClick={() => handleDeleteLink(lnk.id)}
                        className="p-1 text-stone-400 hover:text-red-600 shrink-0"
                        title="Delete link"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            </section>

            {/* Notes */}
            <section className="space-y-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-stone-500">Notes</h3>
              {person.notes.map((n) => (
                <div key={n.id} className="p-3 rounded-xl bg-parchment border border-stoneborder text-xs text-stone-700 flex justify-between gap-2">
                  <p className="whitespace-pre-wrap">{n.content}</p>
                  {user.can_edit && (
                    <button onClick={() => handleDeleteNote(n.id)} className="text-stone-400 hover:text-red-600 shrink-0">
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              ))}
              {user.can_edit && (
                <form onSubmit={handleAddNote} className="flex gap-2">
                  <input
                    type="text"
                    placeholder="Add a note or story…"
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    className="flex-1 text-xs border border-stoneborder rounded-lg px-3 py-2"
                  />
                  <button
                    type="submit"
                    className="text-xs px-3 py-2 rounded-lg bg-forest-600 text-white font-medium hover:bg-forest-700"
                  >
                    Add
                  </button>
                </form>
              )}
            </section>

            {/* Danger zone */}
            {user.can_edit && (
              <div className="pt-4 border-t border-stoneborder flex justify-between items-center">
                <button
                  onClick={async () => {
                    await api.updatePerson(person.id, { is_root: true });
                    onFocusInTree(person.id);
                    onMutated();
                  }}
                  className="text-xs text-forest-700 hover:underline font-medium"
                >
                  Set as default tree root
                </button>
                <button
                  onClick={handleDeletePerson}
                  className="inline-flex items-center gap-1 text-xs text-red-600 hover:underline font-medium"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Delete Person
                </button>
              </div>
            )}
          </>
        )}

        {/* Inline Edit Form */}
        {person && editing && (
          <form onSubmit={saveEdit} className="space-y-3">
            <h3 className="font-serif text-lg font-semibold">Edit Record</h3>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-stone-600 mb-1">Given Name</label>
                <input
                  value={editForm.given_name}
                  onChange={(e) => setEditForm({ ...editForm, given_name: e.target.value })}
                  className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-600 mb-1">Middle Name</label>
                <input
                  value={editForm.middle_name}
                  onChange={(e) => setEditForm({ ...editForm, middle_name: e.target.value })}
                  className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium text-stone-600 mb-1">Surname</label>
                <input
                  value={editForm.surname}
                  onChange={(e) => setEditForm({ ...editForm, surname: e.target.value })}
                  className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-stone-600 mb-1">Sex</label>
                <select
                  value={editForm.sex}
                  onChange={(e) => setEditForm({ ...editForm, sex: e.target.value })}
                  className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2 bg-white"
                >
                  <option value="U">Unknown</option>
                  <option value="M">Male</option>
                  <option value="F">Female</option>
                  <option value="X">Other</option>
                </select>
              </div>
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">FamilySearch ID</label>
              <input
                value={editForm.familysearch_id}
                onChange={(e) => setEditForm({ ...editForm, familysearch_id: e.target.value })}
                className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-stone-600 mb-1">Biography</label>
              <textarea
                rows={4}
                value={editForm.bio}
                onChange={(e) => setEditForm({ ...editForm, bio: e.target.value })}
                className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2"
              />
            </div>
            {(() => {
              const hasDeath = person.events.some((ev) => ev.event_type === 'DEAT');
              return (
                <label
                  className={`flex items-center gap-2 text-sm ${hasDeath ? 'text-stone-400' : 'text-stone-700'}`}
                >
                  <input
                    type="checkbox"
                    checked={hasDeath ? false : editForm.is_living}
                    disabled={hasDeath}
                    onChange={(e) => setEditForm({ ...editForm, is_living: e.target.checked })}
                  />
                  {hasDeath ? 'Living (disabled — Death event recorded)' : 'Living'}
                </label>
              );
            })()}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setEditing(false)}
                className="px-4 py-2 rounded-lg border border-stoneborder text-sm"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-lg bg-forest-600 text-white text-sm font-medium hover:bg-forest-700"
              >
                Save Changes
              </button>
            </div>
          </form>
        )}
      </div>

      {/* Full-screen Media Lightbox */}
      {lightboxIdx !== null && fileMedia[lightboxIdx] && (() => {
        const active = fileMedia[lightboxIdx];
        const isPdf =
          active.mime_type === 'application/pdf' ||
          active.filename.toLowerCase().endsWith('.pdf');
        return (
          <div
            className="fixed inset-0 z-50 bg-black/90 backdrop-blur-sm flex flex-col items-center justify-center p-4 sm:p-8"
            onClick={() => setLightboxIdx(null)}
            role="dialog"
            aria-modal="true"
          >
            {/* Top bar */}
            <div
              className="w-full max-w-4xl flex items-center justify-between gap-3 text-white mb-3"
              onClick={(e) => e.stopPropagation()}
            >
              <div className="min-w-0">
                <div className="text-sm font-medium truncate">
                  {active.title || person?.full_name || 'Media'}
                </div>
                {fileMedia.length > 1 && (
                  <div className="text-xs text-white/60">
                    {lightboxIdx + 1} of {fileMedia.length}
                  </div>
                )}
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <a
                  href={active.file_url!}
                  download={active.title || active.filename}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-2 rounded-lg bg-white/10 hover:bg-white/20 text-white transition"
                >
                  <Download className="w-3.5 h-3.5" /> Download
                </a>
                <button
                  type="button"
                  onClick={() => setLightboxIdx(null)}
                  className="p-2 rounded-lg bg-white/10 hover:bg-white/20 text-white transition"
                  aria-label="Close lightbox"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Content stage */}
            <div
              className="relative w-full max-w-4xl flex-1 flex items-center justify-center min-h-0"
              onClick={(e) => e.stopPropagation()}
            >
              {fileMedia.length > 1 && (
                <button
                  type="button"
                  onClick={() =>
                    setLightboxIdx((lightboxIdx - 1 + fileMedia.length) % fileMedia.length)
                  }
                  className="absolute left-1 sm:left-3 z-10 p-2.5 rounded-full bg-black/60 hover:bg-black/80 text-white transition"
                  aria-label="Previous photo"
                >
                  <ChevronLeft className="w-6 h-6" />
                </button>
              )}

              {isPdf ? (
                <div className="bg-white rounded-2xl p-8 text-center max-w-sm space-y-4">
                  <FileText className="w-12 h-12 text-forest-600 mx-auto" />
                  <div className="font-serif text-lg font-semibold text-ink">
                    {active.title || 'PDF Document'}
                  </div>
                  <p className="text-xs text-stone-500">
                    Download this PDF to view it safely in your device viewer.
                  </p>
                  <a
                    href={active.file_url!}
                    download={active.title || active.filename}
                    className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-forest-600 text-white text-sm font-medium hover:bg-forest-700"
                  >
                    <Download className="w-4 h-4" /> Download PDF
                  </a>
                </div>
              ) : (
                <img
                  src={active.file_url!}
                  alt={active.title}
                  className="max-h-[80dvh] max-w-full object-contain rounded-xl shadow-2xl select-none"
                />
              )}

              {fileMedia.length > 1 && (
                <button
                  type="button"
                  onClick={() => setLightboxIdx((lightboxIdx + 1) % fileMedia.length)}
                  className="absolute right-1 sm:right-3 z-10 p-2.5 rounded-full bg-black/60 hover:bg-black/80 text-white transition"
                  aria-label="Next photo"
                >
                  <ChevronRight className="w-6 h-6" />
                </button>
              )}
            </div>
          </div>
        );
      })()}

      {/* Removal Impact Confirmation / Block Modal */}
      {pendingRemoval && (
        <div
          className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4"
          onClick={() => !removing && setPendingRemoval(null)}
        >
          <div
            className="bg-white rounded-2xl border border-stoneborder shadow-2xl max-w-md w-full p-5 space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start gap-3">
              <div
                className={`p-2 rounded-xl shrink-0 ${
                  pendingRemoval.impact.blocked
                    ? 'bg-red-50 text-red-600'
                    : pendingRemoval.impact.warnings.length > 0
                      ? 'bg-amber-50 text-amber-600'
                      : 'bg-stone-100 text-stone-600'
                }`}
              >
                {pendingRemoval.impact.blocked ? (
                  <ShieldAlert className="w-5 h-5" />
                ) : (
                  <AlertTriangle className="w-5 h-5" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <h3 className="font-serif text-lg font-semibold text-ink">
                  {pendingRemoval.impact.blocked ? 'Action Blocked' : pendingRemoval.title}
                </h3>
                <p className="text-xs text-stone-600 mt-1">
                  {pendingRemoval.impact.blocked
                    ? pendingRemoval.impact.block_reason
                    : pendingRemoval.description}
                </p>
              </div>
            </div>

            {!pendingRemoval.impact.blocked && pendingRemoval.impact.warnings.length > 0 && (
              <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 space-y-1.5">
                <div className="text-xs font-semibold text-amber-900">
                  Impact on your family tree:
                </div>
                <ul className="list-disc pl-4 space-y-1 text-xs text-amber-900/90">
                  {pendingRemoval.impact.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                disabled={removing}
                onClick={() => setPendingRemoval(null)}
                className="px-3.5 py-2 rounded-lg border border-stoneborder text-xs font-medium text-ink hover:bg-stone-50 disabled:opacity-50"
              >
                {pendingRemoval.impact.blocked ? 'Close' : 'Cancel'}
              </button>
              {!pendingRemoval.impact.blocked && (
                <button
                  type="button"
                  disabled={removing}
                  onClick={async () => {
                    setRemoving(true);
                    try {
                      await pendingRemoval.onConfirm();
                      setPendingRemoval(null);
                    } catch (err) {
                      setError(err instanceof Error ? err.message : 'Removal failed');
                      setPendingRemoval(null);
                    } finally {
                      setRemoving(false);
                    }
                  }}
                  className="px-3.5 py-2 rounded-lg bg-red-600 text-white text-xs font-medium hover:bg-red-700 disabled:opacity-50"
                >
                  {removing ? 'Removing…' : pendingRemoval.confirmLabel}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
