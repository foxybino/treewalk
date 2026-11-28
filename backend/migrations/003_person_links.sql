-- Web links / URIs attached to person records (maps to GEDCOM WWW & Gramps <url>)

CREATE TABLE IF NOT EXISTS person_links (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    link_type TEXT NOT NULL DEFAULT 'Web Home',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX IF NOT EXISTS idx_person_links_person ON person_links(person_id);
