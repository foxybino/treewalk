-- Treewalk initial schema (SQLite)

CREATE TABLE IF NOT EXISTS tree_metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS persons (
    id TEXT PRIMARY KEY,
    gedcom_id TEXT UNIQUE,
    given_name TEXT NOT NULL DEFAULT '',
    middle_name TEXT NOT NULL DEFAULT '',
    surname TEXT NOT NULL DEFAULT '',
    name_prefix TEXT NOT NULL DEFAULT '',
    name_suffix TEXT NOT NULL DEFAULT '',
    sex TEXT NOT NULL DEFAULT 'U' CHECK (sex IN ('M', 'F', 'X', 'U')),
    is_living INTEGER NOT NULL DEFAULT 0,
    is_private INTEGER NOT NULL DEFAULT 0,
    is_root INTEGER NOT NULL DEFAULT 0,
    familysearch_id TEXT NOT NULL DEFAULT '',
    bio TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_persons_surname ON persons(surname COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_persons_given ON persons(given_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_persons_gedcom_id ON persons(gedcom_id);

CREATE TABLE IF NOT EXISTS alternate_names (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    name_type TEXT NOT NULL DEFAULT 'aka',
    given_name TEXT NOT NULL DEFAULT '',
    surname TEXT NOT NULL DEFAULT '',
    full_name TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_alt_names_person ON alternate_names(person_id);

CREATE TABLE IF NOT EXISTS families (
    id TEXT PRIMARY KEY,
    gedcom_id TEXT UNIQUE,
    partner1_id TEXT REFERENCES persons(id) ON DELETE SET NULL,
    partner2_id TEXT REFERENCES persons(id) ON DELETE SET NULL,
    relationship_type TEXT NOT NULL DEFAULT 'married',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_families_partner1 ON families(partner1_id);
CREATE INDEX IF NOT EXISTS idx_families_partner2 ON families(partner2_id);

CREATE TABLE IF NOT EXISTS family_children (
    family_id TEXT NOT NULL REFERENCES families(id) ON DELETE CASCADE,
    child_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    relationship TEXT NOT NULL DEFAULT 'biological',
    birth_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (family_id, child_id)
);

CREATE INDEX IF NOT EXISTS idx_family_children_child ON family_children(child_id);

CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY,
    person_id TEXT REFERENCES persons(id) ON DELETE CASCADE,
    family_id TEXT REFERENCES families(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    date_raw TEXT NOT NULL DEFAULT '',
    date_sort TEXT NOT NULL DEFAULT '',
    place TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    value TEXT NOT NULL DEFAULT '',
    cause TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (person_id IS NOT NULL OR family_id IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_events_person ON events(person_id);
CREATE INDEX IF NOT EXISTS idx_events_family ON events(family_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type);

CREATE TABLE IF NOT EXISTS media (
    id TEXT PRIMARY KEY,
    gedcom_id TEXT,
    title TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    file_size INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS media_links (
    media_id TEXT NOT NULL REFERENCES media(id) ON DELETE CASCADE,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('person', 'family', 'event', 'source')),
    entity_id TEXT NOT NULL,
    is_primary INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (media_id, entity_type, entity_id)
);

CREATE INDEX IF NOT EXISTS idx_media_links_entity ON media_links(entity_type, entity_id);

CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY,
    gedcom_id TEXT,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('person', 'family', 'event', 'source')),
    entity_id TEXT NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    is_private INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_notes_entity ON notes(entity_type, entity_id);

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    gedcom_id TEXT,
    title TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT '',
    publication TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS source_links (
    source_id TEXT NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    entity_type TEXT NOT NULL CHECK (entity_type IN ('person', 'family', 'event')),
    entity_id TEXT NOT NULL,
    page TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (source_id, entity_type, entity_id)
);

CREATE INDEX IF NOT EXISTS idx_source_links_entity ON source_links(entity_type, entity_id);

CREATE TABLE IF NOT EXISTS labels (
    id TEXT PRIMARY KEY,
    gedcom_id TEXT,
    name TEXT NOT NULL UNIQUE,
    color TEXT NOT NULL DEFAULT '#4f46e5'
);

CREATE TABLE IF NOT EXISTS person_labels (
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    label_id TEXT NOT NULL REFERENCES labels(id) ON DELETE CASCADE,
    PRIMARY KEY (person_id, label_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_email TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);
