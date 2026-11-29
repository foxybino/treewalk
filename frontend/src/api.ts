import {
  fileToBase64,
  pyodideRpc,
  resetPyodideDemo,
  triggerPyodideExportDownload,
} from './pyodide/bridge';
import type {
  AppRole,
  AppUserRecord,
  AuditEntry,
  AuthUser,
  EventRecord,
  NoteRecord,
  PersonDetail,
  PersonLinkRecord,
  PersonSummary,
  RelationshipPath,
  RemovalImpact,
  SnapshotRecord,
  TreeGraph,
  TreeStats,
} from './types';

export const IS_DEMO_MODE = import.meta.env.VITE_DEMO_MODE === 'pyodide';

async function request<T>(url: string, init?: RequestInit, timeoutMs = 15000): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(url, {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: controller.signal,
      ...init,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new Error('Request timed out. Please try again.');
    }
    throw err;
  } finally {
    window.clearTimeout(timer);
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) message = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
    } catch {
      // ignore non-json error bodies
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get('content-type') || '';
  if (!ct.includes('application/json')) {
    throw new Error('Unexpected response from server (session may have expired — try refreshing).');
  }
  return res.json() as Promise<T>;
}

export const api = {
  authMe: () => (IS_DEMO_MODE ? pyodideRpc<AuthUser>('authMe') : request<AuthUser>('/api/auth/me')),
  stats: () => (IS_DEMO_MODE ? pyodideRpc<TreeStats>('stats') : request<TreeStats>('/api/stats')),

  getTree: (
    rootId?: string | null,
    ancestors = 3,
    descendants = 2,
    full = false,
    expandIds: string[] = [],
  ) => {
    if (IS_DEMO_MODE) {
      return pyodideRpc<TreeGraph>('getTree', {
        rootId: rootId || null,
        ancestors,
        descendants,
        full,
        expandIds,
      });
    }
    const params = new URLSearchParams({
      ancestors: String(ancestors),
      descendants: String(descendants),
    });
    if (rootId) params.set('root_id', rootId);
    if (full) params.set('full', 'true');
    if (expandIds.length > 0) params.set('expand', expandIds.join(','));
    return request<TreeGraph>(`/api/tree?${params.toString()}`);
  },

  listPersons: (opts: {
    q?: string;
    surname?: string;
    label_id?: string;
    has_photo?: boolean;
    limit?: number;
    offset?: number;
  }) => {
    if (IS_DEMO_MODE) {
      return pyodideRpc<{ total: number; items: PersonSummary[] }>('listPersons', opts);
    }
    const params = new URLSearchParams();
    if (opts.q) params.set('q', opts.q);
    if (opts.surname) params.set('surname', opts.surname);
    if (opts.label_id) params.set('label_id', opts.label_id);
    if (opts.has_photo) params.set('has_photo', 'true');
    params.set('limit', String(opts.limit ?? 100));
    params.set('offset', String(opts.offset ?? 0));
    return request<{ total: number; items: PersonSummary[] }>(`/api/persons?${params.toString()}`);
  },

  getPerson: (id: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<PersonDetail>('getPerson', { id })
      : request<PersonDetail>(`/api/persons/${encodeURIComponent(id)}`),

  createPerson: (payload: Record<string, unknown>) =>
    IS_DEMO_MODE
      ? pyodideRpc<PersonDetail>('createPerson', { payload })
      : request<PersonDetail>('/api/persons', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  updatePerson: (id: string, payload: Record<string, unknown>) =>
    IS_DEMO_MODE
      ? pyodideRpc<PersonDetail>('updatePerson', { id, payload })
      : request<PersonDetail>(`/api/persons/${encodeURIComponent(id)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  deletePerson: (id: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('deletePerson', { id })
      : request<void>(`/api/persons/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  addRelative: (
    personId: string,
    payload: {
      relation: 'parent' | 'spouse' | 'child';
      existing_person_id?: string;
      new_person?: Record<string, unknown>;
      family_id?: string;
    },
  ) =>
    IS_DEMO_MODE
      ? pyodideRpc<{ person: PersonDetail }>('addRelative', { personId, payload })
      : request<{ person: PersonDetail }>(`/api/persons/${encodeURIComponent(personId)}/relatives`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  addEvent: (personId: string, payload: Record<string, unknown>) =>
    IS_DEMO_MODE
      ? pyodideRpc<EventRecord>('addEvent', { personId, payload })
      : request<EventRecord>(`/api/persons/${encodeURIComponent(personId)}/events`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  addFamilyEvent: (familyId: string, payload: Record<string, unknown>) =>
    IS_DEMO_MODE
      ? pyodideRpc<EventRecord>('addFamilyEvent', { familyId, payload })
      : request<EventRecord>(`/api/families/${encodeURIComponent(familyId)}/events`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  updateEvent: (eventId: string, payload: Record<string, unknown>) =>
    IS_DEMO_MODE
      ? pyodideRpc<EventRecord>('updateEvent', { eventId, payload })
      : request<EventRecord>(`/api/events/${encodeURIComponent(eventId)}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  deleteEvent: (eventId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('deleteEvent', { eventId })
      : request<void>(`/api/events/${encodeURIComponent(eventId)}`, { method: 'DELETE' }),

  addNote: (personId: string, content: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<NoteRecord>('addNote', { personId, content })
      : request<NoteRecord>(`/api/persons/${encodeURIComponent(personId)}/notes`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ content }),
        }),

  deleteNote: (noteId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('deleteNote', { noteId })
      : request<void>(`/api/notes/${encodeURIComponent(noteId)}`, { method: 'DELETE' }),

  addLink: (personId: string, payload: { url: string; title: string; link_type: string }) =>
    IS_DEMO_MODE
      ? pyodideRpc<PersonLinkRecord>('addLink', { personId, payload })
      : request<PersonLinkRecord>(`/api/persons/${encodeURIComponent(personId)}/links`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        }),

  deleteLink: (linkId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('deleteLink', { linkId })
      : request<void>(`/api/links/${encodeURIComponent(linkId)}`, { method: 'DELETE' }),

  personDeleteImpact: (personId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<RemovalImpact>('personDeleteImpact', { personId })
      : request<RemovalImpact>(`/api/persons/${encodeURIComponent(personId)}/delete-impact`),

  familyDeleteImpact: (familyId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<RemovalImpact>('familyDeleteImpact', { familyId })
      : request<RemovalImpact>(`/api/families/${encodeURIComponent(familyId)}/delete-impact`),

  familyChildUnlinkImpact: (familyId: string, childId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<RemovalImpact>('familyChildUnlinkImpact', { familyId, childId })
      : request<RemovalImpact>(
          `/api/families/${encodeURIComponent(familyId)}/children/${encodeURIComponent(childId)}/unlink-impact`,
        ),

  removeFamilyChild: (familyId: string, childId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('removeFamilyChild', { familyId, childId })
      : request<void>(
          `/api/families/${encodeURIComponent(familyId)}/children/${encodeURIComponent(childId)}`,
          { method: 'DELETE' },
        ),

  deleteFamily: (familyId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('deleteFamily', { familyId })
      : request<void>(`/api/families/${encodeURIComponent(familyId)}`, { method: 'DELETE' }),

  uploadPhoto: async (personId: string, file: File, title = '', isPrimary = true) => {
    if (IS_DEMO_MODE) {
      const base64 = await fileToBase64(file);
      return pyodideRpc<{ id: string; file_url: string }>('uploadPhoto', {
        personId,
        base64,
        title: title || file.name,
        isPrimary,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    fd.append('title', title || file.name);
    fd.append('is_primary', String(isPrimary));
    return request<{ id: string; file_url: string }>(
      `/api/persons/${encodeURIComponent(personId)}/media`,
      { method: 'POST', body: fd },
    );
  },

  findRelationship: (personA: string, personB: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<RelationshipPath>('findRelationship', { personA, personB })
      : request<RelationshipPath>(
          `/api/relationships/path?person_a=${encodeURIComponent(personA)}&person_b=${encodeURIComponent(personB)}`,
        ),

  importFile: async (file: File, replace: boolean) => {
    if (IS_DEMO_MODE) {
      const base64 = await fileToBase64(file);
      return pyodideRpc<{ format: string; counts: Record<string, number> }>('importFile', {
        filename: file.name,
        base64,
        replace,
      });
    }
    const fd = new FormData();
    fd.append('file', file);
    fd.append('replace', String(replace));
    return request<{ format: string; counts: Record<string, number> }>(
      '/api/import',
      { method: 'POST', body: fd },
      120000,
    );
  },

  downloadExport: async (fmt: string) => {
    if (IS_DEMO_MODE) {
      await triggerPyodideExportDownload(fmt);
      return;
    }
    window.location.href = `/api/export/${encodeURIComponent(fmt)}`;
  },

  resetDemo: () => resetPyodideDemo(),

  updateSettings: (payload: { tree_name: string; root_person_id?: string | null }) =>
    request<TreeStats>('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  listUsers: () => request<AppUserRecord[]>('/api/users'),

  preassignUser: (payload: { email: string; app_role: AppRole; display_name?: string }) =>
    request<AppUserRecord>('/api/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updateUserRole: (email: string, app_role: AppRole) =>
    request<AppUserRecord>(`/api/users/${encodeURIComponent(email)}/role`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ app_role }),
    }),

  listAudit: (opts?: { entity_type?: string; actor_email?: string; action?: string; limit?: number }) => {
    if (IS_DEMO_MODE) {
      return pyodideRpc<{ total: number; items: AuditEntry[] }>('listAudit', opts || {});
    }
    const params = new URLSearchParams();
    if (opts?.entity_type) params.set('entity_type', opts.entity_type);
    if (opts?.actor_email) params.set('actor_email', opts.actor_email);
    if (opts?.action) params.set('action', opts.action);
    params.set('limit', String(opts?.limit ?? 150));
    return request<{ total: number; items: AuditEntry[] }>(`/api/audit?${params.toString()}`);
  },

  listSnapshots: () =>
    IS_DEMO_MODE ? pyodideRpc<SnapshotRecord[]>('listSnapshots') : request<SnapshotRecord[]>('/api/snapshots'),

  createSnapshot: (label: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<SnapshotRecord>('createSnapshot', { label })
      : request<SnapshotRecord>('/api/snapshots', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ label }),
        }),

  restoreSnapshot: (snapshotId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<{ restored_snapshot: SnapshotRecord; safety_snapshot: SnapshotRecord }>(
          'restoreSnapshot',
          { snapshotId },
        )
      : request<{ restored_snapshot: SnapshotRecord; safety_snapshot: SnapshotRecord }>(
          `/api/snapshots/${encodeURIComponent(snapshotId)}/restore`,
          { method: 'POST' },
        ),

  deleteSnapshot: (snapshotId: string) =>
    IS_DEMO_MODE
      ? pyodideRpc<void>('deleteSnapshot', { snapshotId })
      : request<void>(`/api/snapshots/${encodeURIComponent(snapshotId)}`, { method: 'DELETE' }),
};

export const SINGLETON_EVENTS = new Set(['BIRT', 'DEAT', 'BURI', 'CREM']);

export const PERSON_EVENT_LABELS: Record<string, string> = {
  BIRT: 'Birth',
  DEAT: 'Death',
  CHR: 'Christening',
  BAPM: 'Baptism',
  BURI: 'Burial',
  CREM: 'Cremation',
  RESI: 'Residence',
  OCCU: 'Occupation',
  GRAD: 'Graduation',
  CENS: 'Census',
  ADOP: 'Adoption',
  IMMI: 'Immigration',
  EMIG: 'Emigration',
  RETI: 'Retirement',
  EVEN: 'Custom Event',
};

export const FAMILY_EVENT_LABELS: Record<string, string> = {
  MARR: 'Marriage',
  DIV: 'Divorce',
  ENGA: 'Engagement',
};

export const EVENT_LABELS: Record<string, string> = {
  ...PERSON_EVENT_LABELS,
  ...FAMILY_EVENT_LABELS,
};

export function formatLifespan(p: Pick<PersonSummary, 'birth_year' | 'death_year' | 'has_death'>): string {
  if (p.birth_year && p.death_year) return `${p.birth_year} – ${p.death_year}`;
  if (p.birth_year && p.has_death) return `b. ${p.birth_year}`;
  if (p.birth_year) return `b. ${p.birth_year}`;
  if (p.death_year) return `d. ${p.death_year}`;
  return '';
}
