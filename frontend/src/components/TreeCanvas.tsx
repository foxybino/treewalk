import React, { useMemo, useRef, useState } from 'react';
import { Focus, Maximize2, Minus, Plus, RotateCcw } from 'lucide-react';
import type { PersonSummary, TreeFamilyEdge, TreeGraph } from '../types';
import { formatLifespan } from '../api';
import { Avatar } from './Avatar';

interface Props {
  graph: TreeGraph;
  selectedPersonId: string | null;
  ancestorsDepth: number;
  descendantsDepth: number;
  onChangeDepth: (ancestors: number, descendants: number) => void;
  onSelectPerson: (personId: string) => void;
  onFocusPerson: (personId: string) => void;
}

interface PositionedNode {
  id: string;
  person: PersonSummary;
  x: number;
  y: number;
  gen: number;
  isRoot: boolean;
}

interface EdgeLine {
  key: string;
  d: string;
  kind: 'spouse' | 'child';
}

const CARD_W = 216;
const CARD_H = 78;
const H_GAP = 32;
const V_GAP = 84;

export function TreeCanvas({
  graph,
  selectedPersonId,
  ancestorsDepth,
  descendantsDepth,
  onChangeDepth,
  onSelectPerson,
  onFocusPerson,
}: Props) {
  const [zoom, setZoom] = useState(0.95);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const dragRef = useRef<{ dragging: boolean; startX: number; startY: number; origX: number; origY: number }>({
    dragging: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
  });

  // Compute deterministic hourglass generation layout
  const { nodes, edges, bounds } = useMemo(() => {
    if (!graph.root_id || !graph.persons[graph.root_id]) {
      return { nodes: [] as PositionedNode[], edges: [] as EdgeLine[], bounds: { minX: 0, maxX: 800, minY: 0, maxY: 600 } };
    }

    const genMap = new Map<string, number>();
    genMap.set(graph.root_id, 0);

    // Assign generations via BFS from root
    const queue: string[] = [graph.root_id];
    const famByPartner = new Map<string, TreeFamilyEdge[]>();
    const famByChild = new Map<string, TreeFamilyEdge[]>();

    for (const f of graph.families) {
      if (f.partner1_id) {
        famByPartner.set(f.partner1_id, [...(famByPartner.get(f.partner1_id) || []), f]);
      }
      if (f.partner2_id) {
        famByPartner.set(f.partner2_id, [...(famByPartner.get(f.partner2_id) || []), f]);
      }
      for (const cid of f.child_ids) {
        famByChild.set(cid, [...(famByChild.get(cid) || []), f]);
      }
    }

    while (queue.length > 0) {
      const curr = queue.shift()!;
      const currGen = genMap.get(curr)!;

      // Parents are gen - 1
      for (const f of famByChild.get(curr) || []) {
        for (const pid of [f.partner1_id, f.partner2_id]) {
          if (pid && graph.persons[pid] && !genMap.has(pid)) {
            genMap.set(pid, currGen - 1);
            queue.push(pid);
          }
        }
        // Siblings share same gen
        for (const sid of f.child_ids) {
          if (graph.persons[sid] && !genMap.has(sid)) {
            genMap.set(sid, currGen);
            queue.push(sid);
          }
        }
      }

      // Spouses share same gen; children are gen + 1
      for (const f of famByPartner.get(curr) || []) {
        for (const sp of [f.partner1_id, f.partner2_id]) {
          if (sp && graph.persons[sp] && !genMap.has(sp)) {
            genMap.set(sp, currGen);
            queue.push(sp);
          }
        }
        for (const cid of f.child_ids) {
          if (graph.persons[cid] && !genMap.has(cid)) {
            genMap.set(cid, currGen + 1);
            queue.push(cid);
          }
        }
      }
    }

    // Group by generation, keeping spouses adjacent
    const rows = new Map<number, string[]>();
    for (const [pid, gen] of genMap.entries()) {
      rows.set(gen, [...(rows.get(gen) || []), pid]);
    }

    const pos = new Map<string, { x: number; y: number; gen: number }>();
    const sortedGens = Array.from(rows.keys()).sort((a, b) => a - b);

    for (const gen of sortedGens) {
      const members = rows.get(gen) || [];
      // Order so partners sit next to each other, and root sits near center
      const ordered: string[] = [];
      const placed = new Set<string>();

      const pushWithSpouse = (pid: string) => {
        if (placed.has(pid)) return;
        placed.add(pid);
        ordered.push(pid);
        for (const f of famByPartner.get(pid) || []) {
          const other = f.partner1_id === pid ? f.partner2_id : f.partner1_id;
          if (other && members.includes(other) && !placed.has(other)) {
            placed.add(other);
            ordered.push(other);
          }
        }
      };

      if (gen === 0 && members.includes(graph.root_id)) {
        pushWithSpouse(graph.root_id);
      }
      for (const pid of members) {
        pushWithSpouse(pid);
      }

      const rowWidth = ordered.length * CARD_W + Math.max(0, ordered.length - 1) * H_GAP;
      const startX = -rowWidth / 2;
      const y = gen * (CARD_H + V_GAP);
      ordered.forEach((pid, idx) => {
        pos.set(pid, { x: startX + idx * (CARD_W + H_GAP), y, gen });
      });
    }

    const positionedNodes: PositionedNode[] = [];
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;

    for (const [pid, p] of pos.entries()) {
      positionedNodes.push({
        id: pid,
        person: graph.persons[pid],
        x: p.x,
        y: p.y,
        gen: p.gen,
        isRoot: pid === graph.root_id,
      });
      minX = Math.min(minX, p.x);
      maxX = Math.max(maxX, p.x + CARD_W);
      minY = Math.min(minY, p.y);
      maxY = Math.max(maxY, p.y + CARD_H);
    }

    // Build SVG connector paths
    const edgeLines: EdgeLine[] = [];
    for (const f of graph.families) {
      const p1 = f.partner1_id ? pos.get(f.partner1_id) : undefined;
      const p2 = f.partner2_id ? pos.get(f.partner2_id) : undefined;

      let unionX: number | null = null;
      let unionY: number | null = null;

      if (p1 && p2) {
        const left = p1.x < p2.x ? p1 : p2;
        const right = p1.x < p2.x ? p2 : p1;
        const x1 = left.x + CARD_W;
        const y1 = left.y + CARD_H / 2;
        const x2 = right.x;
        const y2 = right.y + CARD_H / 2;
        edgeLines.push({
          key: `sp-${f.id}`,
          d: `M ${x1} ${y1} L ${x2} ${y2}`,
          kind: 'spouse',
        });
        unionX = (x1 + x2) / 2;
        unionY = (y1 + y2) / 2;
      } else if (p1) {
        unionX = p1.x + CARD_W / 2;
        unionY = p1.y + CARD_H;
      } else if (p2) {
        unionX = p2.x + CARD_W / 2;
        unionY = p2.y + CARD_H;
      }

      if (unionX !== null && unionY !== null && f.child_ids.length > 0) {
        for (const cid of f.child_ids) {
          const cp = pos.get(cid);
          if (!cp) continue;
          const cx = cp.x + CARD_W / 2;
          const cy = cp.y;
          const midY = unionY + (cy - unionY) * 0.55;
          edgeLines.push({
            key: `ch-${f.id}-${cid}`,
            d: `M ${unionX} ${unionY} C ${unionX} ${midY}, ${cx} ${midY}, ${cx} ${cy}`,
            kind: 'child',
          });
        }
      }
    }

    return {
      nodes: positionedNodes,
      edges: edgeLines,
      bounds: { minX, maxX, minY, maxY },
    };
  }, [graph]);

  const handleMouseDown = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest('button')) return;
    dragRef.current = {
      dragging: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!dragRef.current.dragging) return;
    setPan({
      x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
      y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
    });
  };

  const handleMouseUp = () => {
    dragRef.current.dragging = false;
  };

  const handleWheel = (e: React.WheelEvent) => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const delta = e.deltaY > 0 ? -0.1 : 0.1;
      setZoom((z) => Math.max(0.35, Math.min(2, Number((z + delta).toFixed(2)))));
    }
  };

  const resetView = () => {
    setZoom(0.95);
    setPan({ x: 0, y: 0 });
  };

  if (!graph.root_id || nodes.length === 0) {
    return (
      <div className="h-[calc(100vh-130px)] flex flex-col items-center justify-center text-center px-6">
        <div className="w-16 h-16 rounded-2xl bg-forest-50 text-forest-600 flex items-center justify-center mb-4">
          <Maximize2 className="w-8 h-8" />
        </div>
        <h2 className="font-serif text-2xl font-semibold text-ink mb-2">Your tree is ready to grow</h2>
        <p className="text-stone-600 max-w-md">
          Add your first family member from the People tab, or import an existing GEDCOM or MacFamilyTree (.mftpkg) file.
        </p>
      </div>
    );
  }

  return (
    <div
      className="relative h-[calc(100vh-72px)] w-full overflow-hidden tree-grid-bg select-none cursor-grab active:cursor-grabbing"
      onMouseDown={handleMouseDown}
      onMouseMove={handleMouseMove}
      onMouseUp={handleMouseUp}
      onMouseLeave={handleMouseUp}
      onWheel={handleWheel}
    >
      {/* Floating controls */}
      <div className="absolute top-4 left-4 z-10 flex flex-wrap items-center gap-2 bg-white/95 backdrop-blur border border-stoneborder rounded-xl px-3 py-2 shadow-sm">
        <div className="flex items-center gap-1.5 text-xs text-stone-600">
          <span className="font-medium">Ancestors</span>
          <select
            value={ancestorsDepth}
            onChange={(e) => onChangeDepth(Number(e.target.value), descendantsDepth)}
            className="border border-stoneborder rounded-md px-1.5 py-0.5 bg-parchment text-ink font-medium"
          >
            {[1, 2, 3, 4, 5, 6].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>
        <div className="w-px h-4 bg-stoneborder" />
        <div className="flex items-center gap-1.5 text-xs text-stone-600">
          <span className="font-medium">Descendants</span>
          <select
            value={descendantsDepth}
            onChange={(e) => onChangeDepth(ancestorsDepth, Number(e.target.value))}
            className="border border-stoneborder rounded-md px-1.5 py-0.5 bg-parchment text-ink font-medium"
          >
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>{n}</option>
            ))}
          </select>
        </div>
        <div className="w-px h-4 bg-stoneborder" />
        <button
          onClick={() => setZoom((z) => Math.max(0.35, Number((z - 0.15).toFixed(2))))}
          className="p-1 rounded hover:bg-stone-100 text-stone-700"
          title="Zoom out"
        >
          <Minus className="w-4 h-4" />
        </button>
        <span className="text-xs font-medium w-10 text-center text-stone-700">
          {Math.round(zoom * 100)}%
        </span>
        <button
          onClick={() => setZoom((z) => Math.min(2, Number((z + 0.15).toFixed(2))))}
          className="p-1 rounded hover:bg-stone-100 text-stone-700"
          title="Zoom in"
        >
          <Plus className="w-4 h-4" />
        </button>
        <button
          onClick={resetView}
          className="p-1 rounded hover:bg-stone-100 text-stone-700"
          title="Reset pan & zoom"
        >
          <RotateCcw className="w-4 h-4" />
        </button>
      </div>

      {/* Canvas stage */}
      <div
        className="absolute inset-0 flex items-center justify-center"
        style={{
          transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
          transformOrigin: 'center center',
        }}
      >
        <div className="relative" style={{ width: 0, height: 0 }}>
          {/* SVG connectors */}
          <svg
            className="overflow-visible pointer-events-none absolute top-0 left-0"
            width={Math.max(1, bounds.maxX - bounds.minX)}
            height={Math.max(1, bounds.maxY - bounds.minY)}
          >
            {edges.map((e) => (
              <path
                key={e.key}
                d={e.d}
                fill="none"
                stroke={e.kind === 'spouse' ? '#C9822B' : '#9CA3AF'}
                strokeWidth={e.kind === 'spouse' ? 2.5 : 1.75}
                strokeDasharray={e.kind === 'spouse' ? undefined : undefined}
              />
            ))}
          </svg>

          {/* Person cards */}
          {nodes.map((node) => {
            const isSelected = node.id === selectedPersonId;
            const span = formatLifespan(node.person);
            const borderTone = node.isRoot
              ? 'border-forest-600 ring-2 ring-forest-600/20'
              : isSelected
                ? 'border-amberwarm ring-2 ring-amberwarm/25'
                : 'border-stoneborder hover:border-forest-600/60';

            return (
              <div
                key={node.id}
                style={{
                  position: 'absolute',
                  left: node.x,
                  top: node.y,
                  width: CARD_W,
                  height: CARD_H,
                }}
                onClick={() => onSelectPerson(node.id)}
                className={`group bg-white rounded-xl border ${borderTone} shadow-sm hover:shadow-md transition-all px-3 py-2 flex items-center gap-2.5 cursor-pointer`}
              >
                <Avatar person={node.person} size="md" />
                <div className="min-w-0 flex-1">
                  <div className="font-serif font-semibold text-sm text-ink truncate leading-tight">
                    {node.person.full_name}
                  </div>
                  {span && <div className="text-xs text-stone-500 mt-0.5 truncate">{span}</div>}
                  {node.person.birth_place && (
                    <div className="text-[11px] text-stone-400 truncate">
                      {node.person.birth_place.split(',')[0]}
                    </div>
                  )}
                </div>
                {!node.isRoot && (
                  <button
                    onClick={(e) => {
                      e.stopPropagation();
                      onFocusPerson(node.id);
                    }}
                    title="Center tree on this person"
                    className="opacity-0 group-hover:opacity-100 transition-opacity p-1.5 rounded-lg bg-forest-50 text-forest-700 hover:bg-forest-100"
                  >
                    <Focus className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Hint footer */}
      <div className="absolute bottom-4 right-4 text-xs text-stone-500 bg-white/90 backdrop-blur border border-stoneborder rounded-lg px-3 py-1.5 shadow-sm">
        Drag to pan · Click card for details · Hover & click target icon to re-center tree
      </div>
    </div>
  );
}
