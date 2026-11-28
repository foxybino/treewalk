import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, FileArchive, ShieldAlert, Upload } from 'lucide-react';
import { api, IS_DEMO_MODE } from '../api';
import type { AuthUser } from '../types';

interface Props {
  user: AuthUser;
  onImported: () => void;
}

const EXPORT_FORMATS = [
  {
    id: 'gedcom7',
    title: 'GEDCOM 7.0 (.ged)',
    desc: 'Latest FamilySearch genealogy standard (UTF-8). Best for modern genealogy software.',
  },
  {
    id: 'gedcom7-zip',
    title: 'GEDCOM 7.0 Archive (.gdz)',
    desc: 'Complete GEDCOM 7.0 bundle including all attached family photos and media.',
  },
  {
    id: 'gedcom551',
    title: 'GEDCOM 5.5.1 (.ged)',
    desc: 'Universal legacy standard compatible with MacFamilyTree, Ancestry, and MyHeritage.',
  },
  {
    id: 'gedcom551-zip',
    title: 'GEDCOM 5.5.1 + Media (.zip)',
    desc: 'GEDCOM 5.5.1 file packaged with all media files in a single archive.',
  },
  {
    id: 'gramps',
    title: 'Gramps XML (.gramps)',
    desc: 'Open-source Gramps desktop genealogy format.',
  },
  {
    id: 'gedcomx',
    title: 'GEDCOM-X JSON (.json)',
    desc: 'Structured JSON standard for developers, archives, and API integrations.',
  },
  {
    id: 'csv',
    title: 'Spreadsheet (.csv)',
    desc: 'Flat table of individuals with vital dates and places for Excel or Google Sheets.',
  },
];

export function ImportExportView({ user, onImported }: Props) {
  const [replace, setReplace] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<{ format: string; counts: Record<string, number> } | null>(null);

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError('');
    setResult(null);
    try {
      const res = await api.importFile(file, replace);
      setResult(res);
      onImported();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Import failed');
    } finally {
      setUploading(false);
      e.target.value = '';
    }
  };

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-8 space-y-10">
      {IS_DEMO_MODE && (
        <div className="p-4 rounded-2xl bg-amber-50 border border-amber-200 flex items-start gap-3 text-sm text-amber-950">
          <AlertTriangle className="w-5 h-5 text-amberwarm shrink-0 mt-0.5" />
          <div>
            <div className="font-semibold">Save your work before leaving this demo</div>
            <p className="text-xs mt-1 leading-relaxed text-amber-900">
              This GitHub Pages PWA runs Python and SQLite entirely inside your browser via Pyodide.
              Any files you import or edits you make stay 100% on your device (never uploaded to a server),
              but browser storage is temporary. Download a <strong>GEDCOM 7.0 Archive (.gdz)</strong> or{' '}
              <strong>Gramps XML</strong> export below to preserve your tree permanently.
            </p>
          </div>
        </div>
      )}

      {/* Export section */}
      <section className="space-y-4">
        <div>
          <h2 className="font-serif text-2xl font-bold text-ink">Export Family Tree</h2>
          <p className="text-sm text-stone-600 mt-1">
            Download your genealogy data in open, standardized formats at any time.
          </p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {EXPORT_FORMATS.map((fmt) => (
            <button
              key={fmt.id}
              type="button"
              onClick={() => api.downloadExport(fmt.id)}
              className="group bg-white rounded-2xl border border-stoneborder hover:border-forest-600 p-4 flex flex-col justify-between gap-3 shadow-sm hover:shadow transition text-left"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="font-serif font-semibold text-ink">{fmt.title}</span>
                  <Download className="w-4 h-4 text-forest-600 group-hover:translate-y-0.5 transition-transform" />
                </div>
                <p className="text-xs text-stone-500 mt-1.5 leading-relaxed">{fmt.desc}</p>
              </div>
              <span className="text-xs font-medium text-forest-700">Download →</span>
            </button>
          ))}
        </div>
      </section>

      {/* Import section */}
      <section className="space-y-4">
        <div>
          <h2 className="font-serif text-2xl font-bold text-ink">Import Data</h2>
          <p className="text-sm text-stone-600 mt-1">
            Import a GEDCOM file (<code>.ged</code>), a zipped GEDCOM + media folder (<code>.zip</code> / <code>.gdz</code>), or a zipped MacFamilyTree package (<code>.mftpkg.zip</code>).
          </p>
        </div>

        {!user.can_admin ? (
          <div className="p-5 rounded-2xl bg-amber-50 border border-amber-200 flex items-start gap-3 text-sm text-amber-900">
            <ShieldAlert className="w-5 h-5 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Admin role required for bulk imports</div>
              <p className="text-xs mt-1">
                You are signed in as <strong>{user.email}</strong> ({user.primary_role}). Ask a proxy auth admin to import new archives.
              </p>
            </div>
          </div>
        ) : (
          <div className="bg-white rounded-2xl border border-stoneborder p-6 space-y-4 shadow-sm">
            <label className="flex items-center gap-2 text-sm text-stone-700">
              <input
                type="checkbox"
                checked={replace}
                onChange={(e) => setReplace(e.target.checked)}
              />
              Replace existing tree records before importing (uncheck to merge)
            </label>

            <label className="flex flex-col items-center justify-center border-2 border-dashed border-stone-300 hover:border-forest-600 rounded-xl p-8 cursor-pointer bg-parchment/50 transition">
              {uploading ? (
                <FileArchive className="w-8 h-8 text-forest-600 animate-pulse mb-2" />
              ) : (
                <Upload className="w-8 h-8 text-forest-600 mb-2" />
              )}
              <span className="font-medium text-sm text-ink">
                {uploading ? 'Importing genealogy archive…' : 'Choose .ged, .zip, .gdz, or .mftpkg.zip file'}
              </span>
              <span className="text-xs text-stone-500 mt-1">
                Supports GEDCOM 5.5.1, GEDCOM 7.0, and MacFamilyTree .mftpkg
              </span>
              <input
                type="file"
                accept=".ged,.gedcom,.zip,.gdz"
                disabled={uploading}
                onChange={handleUpload}
                className="hidden"
              />
            </label>

            {error && (
              <div className="p-3 rounded-xl bg-red-50 border border-red-200 text-red-700 text-sm">
                {error}
              </div>
            )}

            {result && (
              <div className="p-4 rounded-xl bg-forest-50 border border-forest-100 text-forest-800 text-sm flex items-start gap-3">
                <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5 text-forest-600" />
                <div>
                  <div className="font-semibold">
                    Import complete ({result.format.toUpperCase()})
                  </div>
                  <div className="text-xs mt-1">
                    Imported {result.counts.persons} people, {result.counts.families} families,{' '}
                    {result.counts.events} events, and {result.counts.media} media records.
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
