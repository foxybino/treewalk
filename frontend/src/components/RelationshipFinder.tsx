import { useEffect, useState } from 'react';
import { ArrowRight, GitBranch } from 'lucide-react';
import { api, formatLifespan } from '../api';
import type { PersonSummary, RelationshipPath } from '../types';
import { Avatar } from './Avatar';

interface Props {
  onSelectPerson: (id: string) => void;
}

function PersonPicker({
  label,
  selected,
  onSelect,
}: {
  label: string;
  selected: PersonSummary | null;
  onSelect: (p: PersonSummary) => void;
}) {
  const [q, setQ] = useState('');
  const [results, setResults] = useState<PersonSummary[]>([]);

  useEffect(() => {
    const t = setTimeout(() => {
      api.listPersons({ q, limit: 12 }).then((r) => setResults(r.items)).catch(() => {});
    }, 150);
    return () => clearTimeout(t);
  }, [q]);

  return (
    <div className="bg-white rounded-2xl border border-stoneborder p-4 space-y-3">
      <div className="text-xs font-semibold uppercase tracking-wider text-stone-500">{label}</div>
      {selected ? (
        <div className="flex items-center justify-between p-2.5 rounded-xl bg-forest-50 border border-forest-100">
          <div className="flex items-center gap-2.5">
            <Avatar person={selected} size="sm" />
            <div>
              <div className="font-serif font-semibold text-sm text-ink">{selected.full_name}</div>
              <div className="text-xs text-stone-500">{formatLifespan(selected)}</div>
            </div>
          </div>
          <button
            onClick={() => onSelect(null as unknown as PersonSummary)}
            className="text-xs text-forest-700 font-medium hover:underline"
          >
            Change
          </button>
        </div>
      ) : (
        <>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search person by name…"
            className="w-full text-sm border border-stoneborder rounded-lg px-3 py-2"
          />
          <div className="max-h-48 overflow-y-auto space-y-1">
            {results.map((p) => (
              <button
                key={p.id}
                onClick={() => onSelect(p)}
                className="w-full flex items-center gap-2 p-2 rounded-lg hover:bg-parchment text-left text-xs"
              >
                <Avatar person={p} size="sm" />
                <div>
                  <div className="font-semibold text-ink">{p.full_name}</div>
                  <div className="text-stone-500">{formatLifespan(p)}</div>
                </div>
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export function RelationshipFinder({ onSelectPerson }: Props) {
  const [personA, setPersonA] = useState<PersonSummary | null>(null);
  const [personB, setPersonB] = useState<PersonSummary | null>(null);
  const [result, setResult] = useState<RelationshipPath | null>(null);

  useEffect(() => {
    if (personA && personB) {
      api.findRelationship(personA.id, personB.id).then(setResult).catch(() => setResult(null));
    } else {
      setResult(null);
    }
  }, [personA, personB]);

  return (
    <div className="max-w-4xl mx-auto px-4 sm:px-6 py-8 space-y-6">
      <div>
        <h2 className="font-serif text-2xl font-bold text-ink">Relationship Finder</h2>
        <p className="text-sm text-stone-600 mt-1">
          Pick any two people in the tree to discover how they are connected.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <PersonPicker label="First Person" selected={personA} onSelect={setPersonA} />
        <PersonPicker label="Second Person" selected={personB} onSelect={setPersonB} />
      </div>

      {result && (
        <div className="bg-white rounded-2xl border border-stoneborder p-6 space-y-4 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-forest-50 text-forest-700 flex items-center justify-center">
              <GitBranch className="w-5 h-5" />
            </div>
            <div>
              <div className="text-xs text-stone-500">Connection</div>
              <div className="font-serif text-xl font-bold text-ink">{result.label}</div>
            </div>
          </div>

          {result.connected && result.steps.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 pt-2">
              {result.steps.map((step, idx) => (
                <div key={step.person.id} className="flex items-center gap-2">
                  {idx > 0 && (
                    <div className="flex items-center gap-1 text-[11px] text-stone-500 px-1.5">
                      <ArrowRight className="w-3.5 h-3.5 text-amberwarm" />
                      <span className="capitalize">{step.edge}</span>
                    </div>
                  )}
                  <button
                    onClick={() => onSelectPerson(step.person.id)}
                    className="flex items-center gap-2 px-3 py-2 rounded-xl border border-stoneborder hover:border-forest-600 bg-parchment/60"
                  >
                    <Avatar person={step.person} size="sm" />
                    <span className="text-xs font-semibold text-ink">{step.person.full_name}</span>
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
