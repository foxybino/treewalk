export type AppRole = 'default' | 'viewer' | 'editor' | 'admin' | 'super_admin';

export interface AuthUser {
  email: string;
  display_name: string;
  roles: string[];
  app_role: AppRole | string;
  primary_role: 'founder' | 'super_admin' | 'admin' | 'editor' | 'viewer' | string;
  is_founder: boolean;
  can_view: boolean;
  can_edit: boolean;
  can_admin: boolean;
  can_manage_users: boolean;
  auth_mode: string;
}

export interface AppUserRecord {
  email: string;
  display_name: string;
  homelab_roles: string;
  homelab_roles_list: string[];
  app_role: AppRole;
  is_founder: boolean;
  first_seen_at: string;
  last_seen_at: string;
  updated_by: string;
  updated_at: string;
}

export interface AuditEntry {
  id: number;
  actor_email: string;
  action: string;
  entity_type: string;
  entity_id: string;
  summary: string;
  before_json: string;
  after_json: string;
  created_at: string;
}

export interface SnapshotRecord {
  id: string;
  label: string;
  trigger_type: 'manual' | 'auto_pre_import' | 'auto_pre_rollback';
  created_by: string;
  created_at: string;
  person_count: number;
  family_count: number;
  event_count: number;
  db_filename: string;
  size_bytes: number;
}

export interface Label {
  id: string;
  name: string;
  color: string;
}

export interface PersonSummary {
  id: string;
  gedcom_id: string | null;
  given_name: string;
  middle_name: string;
  surname: string;
  name_prefix: string;
  name_suffix: string;
  full_name: string;
  sex: 'M' | 'F' | 'X' | 'U';
  is_living: boolean;
  is_private: boolean;
  is_root: boolean;
  birth_date: string;
  birth_year: string;
  birth_place: string;
  death_date: string;
  death_year: string;
  death_place: string;
  has_death: boolean;
  photo_url: string | null;
  labels: Label[];
}

export interface EventRecord {
  id: string;
  person_id: string | null;
  family_id: string | null;
  event_type: string;
  date_raw: string;
  date_sort: string;
  place: string;
  description: string;
  value: string;
  cause: string;
}

export interface AlternateName {
  id: string;
  person_id: string;
  name_type: string;
  given_name: string;
  surname: string;
  full_name: string;
}

export interface NoteRecord {
  id: string;
  entity_type: string;
  entity_id: string;
  content: string;
  is_private: number;
  created_at: string;
}

export interface PersonLinkRecord {
  id: string;
  person_id: string;
  url: string;
  title: string;
  link_type: string;
  created_at: string;
}

export interface MediaRecord {
  id: string;
  title: string;
  filename: string;
  mime_type: string;
  url: string;
  file_url: string | null;
  is_primary: number;
}

export interface SourceRecord {
  id: string;
  title: string;
  author: string;
  publication: string;
  text: string;
  url: string;
  page: string;
}

export interface ParentFamily {
  family_id: string;
  relationship: string;
  parents: PersonSummary[];
  siblings: PersonSummary[];
}

export interface SpouseFamily {
  family_id: string;
  relationship_type: string;
  notes: string;
  spouse: PersonSummary | null;
  children: PersonSummary[];
  events: EventRecord[];
}

export interface PersonDetail extends PersonSummary {
  familysearch_id: string;
  bio: string;
  created_at: string;
  updated_at: string;
  alternate_names: AlternateName[];
  events: EventRecord[];
  notes: NoteRecord[];
  links: PersonLinkRecord[];
  media: MediaRecord[];
  sources: SourceRecord[];
  parent_families: ParentFamily[];
  spouse_families: SpouseFamily[];
}

export interface TreeFamilyEdge {
  id: string;
  partner1_id: string | null;
  partner2_id: string | null;
  relationship_type: string;
  marriage_date: string;
  marriage_place: string;
  child_ids: string[];
}

export interface TreeGraph {
  root_id: string | null;
  persons: Record<string, PersonSummary>;
  families: TreeFamilyEdge[];
  expandable?: Record<string, { ancestors: boolean; descendants: boolean }>;
}

export interface TreeStats {
  tree_name: string;
  root_person_id: string | null;
  persons: number;
  families: number;
  events: number;
  media: number;
  sources: number;
  earliest_birth_year: string | null;
  top_surnames: { surname: string; count: number }[];
  labels: Label[];
}

export interface RelationshipPath {
  connected: boolean;
  label: string;
  steps: { person: PersonSummary; edge: string }[];
}

export interface RemovalImpact {
  blocked: boolean;
  block_reason: string | null;
  warnings: string[];
  orphaned_people: { id: string; full_name: string }[];
  splits_tree: boolean;
  new_components: number;
  deleted_events: { event_type: string; label: string; date_raw: string }[];
  unlinked_children: { id: string; full_name: string }[];
}
