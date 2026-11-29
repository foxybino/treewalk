import React, { useMemo, useRef, useState } from 'react';
import { Info, Maximize2, Minus, MoreHorizontal, Plus, RotateCcw } from 'lucide-react';
import type { PersonSummary, TreeFamilyEdge, TreeGraph } from '../types';
import { formatLifespan } from '../api';
import { Avatar } from './Avatar';

interface Props {
  graph: TreeGraph;
  selectedPersonId: string | null;
  fullTree: boolean;
  onToggleFullTree: (full: boolean) => void;
  onExpandPerson: (personId: string) => void;
  onSelectPerson: (personId: string) => void;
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
  label: string;
  sublabel?: string;
  midX: number;
  midY: number;
}

const CARD_W = 216;
const CARD_H = 78;
const H_GAP = 32;
const V_GAP = 84;

export function TreeCanvas({
  graph,
  selectedPersonId,
  fullTree,
  onToggleFullTree,
  onExpandPerson,
  onSelectPerson,
}: Props) {
  const [zoom, setZoom] = useState(0.95);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [offsets, setOffsets] = useState<Record<string, { dx: number; dy: number }>>(() => {
    try {
      const saved = localStorage.getItem('treewalk_node_offsets');
      return saved ? (JSON.parse(saved) as Record<string, { dx: number; dy: number }>) : {};
    } catch {
      return {};
    }
  });
  const [draggingNodeId, setDraggingNodeId] = useState<string | null>(null);
  const [hoveredEdgeKey, setHoveredEdgeKey] = useState<string | null>(null);
  const [tappedEdgeKey, setTappedEdgeKey] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const nodeDragRef = useRef<{
    nodeId: string | null;
    moved: boolean;
    startX: number;
    startY: number;
    origDx: number;
    origDy: number;
  }>({
    nodeId: null,
    moved: false,
    startX: 0,
    startY: 0,
    origDx: 0,
    origDy: 0,
  });
  const dragRef = useRef<{
    dragging: boolean;
    moved: boolean;
    startX: number;
    startY: number;
    origX: number;
    origY: number;
  }>({
    dragging: false,
    moved: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
  });

  const updateOffset = (nodeId: string, dx: number, dy: number) => {
    setOffsets((prev) => {
      const next = { ...prev, [nodeId]: { dx, dy } };
      try {
        localStorage.setItem('treewalk_node_offsets', JSON.stringify(next));
      } catch {
        // ignore storage quota errors
      }
      return next;
    });
  };
  const pinchRef = useRef<{
    active: boolean;
    startDist: number;
    startZoom: number;
    startMidX: number;
    startMidY: number;
    origPanX: number;
    origPanY: number;
  }>({
    active: false,
    startDist: 0,
    startZoom: 1,
    startMidX: 0,
    startMidY: 0,
    origPanX: 0,
    origPanY: 0,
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

    // In Full Tree mode, also lay out any disconnected branches below the main tree
    if (fullTree) {
      let nextBaseGen = Math.max(0, ...Array.from(genMap.values())) + 2;
      for (const pid of Object.keys(graph.persons)) {
        if (genMap.has(pid)) continue;
        genMap.set(pid, nextBaseGen);
        const subQ: string[] = [pid];
        while (subQ.length > 0) {
          const c = subQ.shift()!;
          const cg = genMap.get(c)!;
          for (const f of famByChild.get(c) || []) {
            for (const pr of [f.partner1_id, f.partner2_id]) {
              if (pr && graph.persons[pr] && !genMap.has(pr)) {
                genMap.set(pr, cg - 1);
                subQ.push(pr);
              }
            }
            for (const sid of f.child_ids) {
              if (graph.persons[sid] && !genMap.has(sid)) {
                genMap.set(sid, cg);
                subQ.push(sid);
              }
            }
          }
          for (const f of famByPartner.get(c) || []) {
            for (const sp of [f.partner1_id, f.partner2_id]) {
              if (sp && graph.persons[sp] && !genMap.has(sp)) {
                genMap.set(sp, cg);
                subQ.push(sp);
              }
            }
            for (const cid of f.child_ids) {
              if (graph.persons[cid] && !genMap.has(cid)) {
                genMap.set(cid, cg + 1);
                subQ.push(cid);
              }
            }
          }
        }
        nextBaseGen = Math.max(nextBaseGen, ...Array.from(genMap.values())) + 2;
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
        const off = offsets[pid] || { dx: 0, dy: 0 };
        pos.set(pid, { x: startX + idx * (CARD_W + H_GAP) + off.dx, y: y + off.dy, gen });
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

    // Build SVG connector paths with human-readable relationship labels
    const edgeLines: EdgeLine[] = [];
    for (const f of graph.families) {
      const p1 = f.partner1_id ? pos.get(f.partner1_id) : undefined;
      const p2 = f.partner2_id ? pos.get(f.partner2_id) : undefined;
      const p1Person = f.partner1_id ? graph.persons[f.partner1_id] : undefined;
      const p2Person = f.partner2_id ? graph.persons[f.partner2_id] : undefined;

      let unionX: number | null = null;
      let unionY: number | null = null;

      if (p1 && p2) {
        const left = p1.x < p2.x ? p1 : p2;
        const right = p1.x < p2.x ? p2 : p1;
        const x1 = left.x + CARD_W;
        const y1 = left.y + CARD_H / 2;
        const x2 = right.x;
        const y2 = right.y + CARD_H / 2;
        const relLabel =
          f.relationship_type === 'divorced'
            ? 'Divorced'
            : f.relationship_type === 'married'
              ? 'Married'
              : f.relationship_type
                ? f.relationship_type.charAt(0).toUpperCase() + f.relationship_type.slice(1)
                : 'Spouses';
        const pairNames = [p1Person?.full_name, p2Person?.full_name].filter(Boolean).join(' & ');
        const marrBits = [
          f.marriage_date ? `m. ${f.marriage_date}` : '',
          f.marriage_place ? f.marriage_place.split(',')[0] : '',
        ]
          .filter(Boolean)
          .join(' · ');
        edgeLines.push({
          key: `sp-${f.id}`,
          d: `M ${x1} ${y1} L ${x2} ${y2}`,
          kind: 'spouse',
          label: pairNames ? `${relLabel}: ${pairNames}` : relLabel,
          sublabel: marrBits || undefined,
          midX: (x1 + x2) / 2,
          midY: (y1 + y2) / 2,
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
        const parentNames = [p1Person?.given_name || p1Person?.full_name, p2Person?.given_name || p2Person?.full_name]
          .filter(Boolean)
          .join(' & ');
        for (const cid of f.child_ids) {
          const cp = pos.get(cid);
          if (!cp) continue;
          const childPerson = graph.persons[cid];
          const cx = cp.x + CARD_W / 2;
          const cy = cp.y;
          const midY = unionY + (cy - unionY) * 0.55;
          const birthStr = childPerson?.birth_date || childPerson?.birth_year || '';
          const childSub = [
            childPerson?.full_name || '',
            birthStr ? `b. ${birthStr}` : '',
          ]
            .filter(Boolean)
            .join(' · ');
          edgeLines.push({
            key: `ch-${f.id}-${cid}`,
            d: `M ${unionX} ${unionY} C ${unionX} ${midY}, ${cx} ${midY}, ${cx} ${cy}`,
            kind: 'child',
            label: parentNames
              ? `Child of ${parentNames}`
              : 'Parent → Child',
            sublabel: childSub || undefined,
            midX: (unionX + cx) / 2,
            midY: (unionY + cy) / 2,
          });
        }
      }
    }

    return {
      nodes: positionedNodes,
      edges: edgeLines,
      bounds: { minX, maxX, minY, maxY },
    };
  }, [graph, fullTree, offsets]);

  const startNodeDrag = (nodeId: string, clientX: number, clientY: number) => {
    const cur = offsets[nodeId] || { dx: 0, dy: 0 };
    nodeDragRef.current = {
      nodeId,
      moved: false,
      startX: clientX,
      startY: clientY,
      origDx: cur.dx,
      origDy: cur.dy,
    };
    setDraggingNodeId(nodeId);
  };

  const handleMouseDown = (e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest('button, select, [data-edge-hit]')) return;
    if (nodeDragRef.current.nodeId) return;
    setTappedEdgeKey(null);
    dragRef.current = {
      dragging: true,
      moved: false,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const handleMouseMove = (e: React.MouseEvent) => {
    if (nodeDragRef.current.nodeId) {
      const dxScreen = e.clientX - nodeDragRef.current.startX;
      const dyScreen = e.clientY - nodeDragRef.current.startY;
      if (Math.abs(dxScreen) > 5 || Math.abs(dyScreen) > 5) {
        nodeDragRef.current.moved = true;
      }
      if (nodeDragRef.current.moved) {
        updateOffset(
          nodeDragRef.current.nodeId,
          nodeDragRef.current.origDx + dxScreen / zoom,
          nodeDragRef.current.origDy + dyScreen / zoom,
        );
      }
      return;
    }
    if (!dragRef.current.dragging) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    if (Math.abs(dx) > 4 || Math.abs(dy) > 4) dragRef.current.moved = true;
    setPan({
      x: dragRef.current.origX + dx,
      y: dragRef.current.origY + dy,
    });
  };

  const handleMouseUp = () => {
    dragRef.current.dragging = false;
    if (nodeDragRef.current.nodeId) {
      nodeDragRef.current.nodeId = null;
      setDraggingNodeId(null);
    }
  };

  // Touch pan (1 finger on canvas), node drag (1 finger on card), + pinch-to-zoom (2 fingers)
  const handleTouchStart = (e: React.TouchEvent) => {
    if ((e.target as HTMLElement).closest('button, select, [data-edge-hit]')) return;
    if (e.touches.length === 2) {
      dragRef.current.dragging = false;
      nodeDragRef.current.nodeId = null;
      setDraggingNodeId(null);
      const [t1, t2] = [e.touches[0], e.touches[1]];
      const dist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
      pinchRef.current = {
        active: true,
        startDist: Math.max(dist, 1),
        startZoom: zoom,
        startMidX: (t1.clientX + t2.clientX) / 2,
        startMidY: (t1.clientY + t2.clientY) / 2,
        origPanX: pan.x,
        origPanY: pan.y,
      };
    } else if (e.touches.length === 1 && !nodeDragRef.current.nodeId) {
      pinchRef.current.active = false;
      const t = e.touches[0];
      dragRef.current = {
        dragging: true,
        moved: false,
        startX: t.clientX,
        startY: t.clientY,
        origX: pan.x,
        origY: pan.y,
      };
    }
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (e.touches.length === 2 && pinchRef.current.active) {
      const [t1, t2] = [e.touches[0], e.touches[1]];
      const dist = Math.hypot(t2.clientX - t1.clientX, t2.clientY - t1.clientY);
      const midX = (t1.clientX + t2.clientX) / 2;
      const midY = (t1.clientY + t2.clientY) / 2;
      const scaleRatio = dist / pinchRef.current.startDist;
      const nextZoom = Math.max(0.35, Math.min(2.2, Number((pinchRef.current.startZoom * scaleRatio).toFixed(3))));
      const rect = containerRef.current?.getBoundingClientRect();
      const cx = rect ? rect.left + rect.width / 2 : 0;
      const cy = rect ? rect.top + rect.height / 2 : 0;
      const actualRatio = nextZoom / pinchRef.current.startZoom;
      const dx = midX - pinchRef.current.startMidX;
      const dy = midY - pinchRef.current.startMidY;
      setZoom(nextZoom);
      setPan({
        x: (pinchRef.current.origPanX - (pinchRef.current.startMidX - cx)) * actualRatio + (pinchRef.current.startMidX - cx) + dx,
        y: (pinchRef.current.origPanY - (pinchRef.current.startMidY - cy)) * actualRatio + (pinchRef.current.startMidY - cy) + dy,
      });
    } else if (e.touches.length === 1 && nodeDragRef.current.nodeId) {
      const t = e.touches[0];
      const dxScreen = t.clientX - nodeDragRef.current.startX;
      const dyScreen = t.clientY - nodeDragRef.current.startY;
      if (Math.abs(dxScreen) > 6 || Math.abs(dyScreen) > 6) {
        nodeDragRef.current.moved = true;
      }
      if (nodeDragRef.current.moved) {
        updateOffset(
          nodeDragRef.current.nodeId,
          nodeDragRef.current.origDx + dxScreen / zoom,
          nodeDragRef.current.origDy + dyScreen / zoom,
        );
      }
    } else if (e.touches.length === 1 && dragRef.current.dragging) {
      const t = e.touches[0];
      const dx = t.clientX - dragRef.current.startX;
      const dy = t.clientY - dragRef.current.startY;
      if (Math.abs(dx) > 6 || Math.abs(dy) > 6) dragRef.current.moved = true;
      setPan({
        x: dragRef.current.origX + dx,
        y: dragRef.current.origY + dy,
      });
    }
  };

  const handleTouchEnd = (e: React.TouchEvent) => {
    if (e.touches.length < 2) {
      pinchRef.current.active = false;
    }
    if (e.touches.length === 0) {
      dragRef.current.dragging = false;
      if (nodeDragRef.current.nodeId) {
        nodeDragRef.current.nodeId = null;
        setDraggingNodeId(null);
      }
    }
  };

  const handleWheel = (e: React.WheelEvent) => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const delta = e.deltaY > 0 ? -0.1 : 0.1;
      setZoom((z) => Math.max(0.35, Math.min(2.2, Number((z + delta).toFixed(2)))));
    }
  };

  const hasCustomLayout = Object.keys(offsets).length > 0;

  const resetView = () => {
    setZoom(0.95);
    setPan({ x: 0, y: 0 });
    setOffsets({});
    try {
      localStorage.removeItem('treewalk_node_offsets');
    } catch {
      // ignore
    }
  };

  if (!graph.root_id || nodes.length === 0) {
    return (
      <div className="h-[calc(100dvh-130px)] flex flex-col items-center justify-center text-center px-6">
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
      ref={containerRef}
      style={{ touchAction: 'none' }}
      className="relative h-[calc(100dvh-64px)] w-full overflow-hidden tree-grid-bg select-none cursor-grab active:cursor-grabbing"
      onMouseDown={handleMouseDown}
      onMouseMove={handleMouseMove}
      onMouseUp={handleMouseUp}
      onMouseLeave={handleMouseUp}
      onTouchStart={handleTouchStart}
      onTouchMove={handleTouchMove}
      onTouchEnd={handleTouchEnd}
      onWheel={handleWheel}
    >
      {/* Floating controls */}
      <div className="absolute top-3 left-3 right-3 sm:right-auto z-10 flex flex-wrap items-center gap-1.5 sm:gap-2 bg-white/95 backdrop-blur border border-stoneborder rounded-xl px-2.5 sm:px-3 py-1.5 sm:py-2 shadow-sm">
        <div className="inline-flex rounded-lg bg-parchment p-0.5 border border-stoneborder">
          <button
            type="button"
            onClick={() => onToggleFullTree(false)}
            className={`px-2.5 py-1 rounded-md text-xs font-medium transition ${
              !fullTree ? 'bg-white text-forest-700 shadow-sm' : 'text-stone-600 hover:text-ink'
            }`}
            title="Focused view around the selected person — click ··· to expand branches"
          >
            Focused
          </button>
          <button
            type="button"
            onClick={() => onToggleFullTree(true)}
            className={`px-2.5 py-1 rounded-md text-xs font-medium transition ${
              fullTree ? 'bg-white text-forest-700 shadow-sm' : 'text-stone-600 hover:text-ink'
            }`}
            title="Show every person in the entire family tree"
          >
            Full Tree
          </button>
        </div>
        <div className="w-px h-4 bg-stoneborder" />
        <button
          onClick={() => setZoom((z) => Math.max(0.35, Number((z - 0.15).toFixed(2))))}
          className="p-1.5 rounded hover:bg-stone-100 text-stone-700"
          title="Zoom out"
        >
          <Minus className="w-4 h-4" />
        </button>
        <span className="text-xs font-medium w-9 text-center text-stone-700">
          {Math.round(zoom * 100)}%
        </span>
        <button
          onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.15).toFixed(2))))}
          className="p-1.5 rounded hover:bg-stone-100 text-stone-700"
          title="Zoom in"
        >
          <Plus className="w-4 h-4" />
        </button>
        <button
          onClick={resetView}
          className="inline-flex items-center gap-1 p-1.5 rounded hover:bg-stone-100 text-stone-700 text-xs"
          title="Reset pan, zoom, and dragged card positions"
        >
          <RotateCcw className="w-4 h-4" />
          {hasCustomLayout && <span className="hidden sm:inline font-medium">Reset</span>}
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
          {/* SVG connectors with interactive hover/tap hit targets */}
          <svg
            className="overflow-visible absolute top-0 left-0"
            style={{ pointerEvents: 'none' }}
            width={Math.max(1, bounds.maxX - bounds.minX)}
            height={Math.max(1, bounds.maxY - bounds.minY)}
          >
            {edges.map((e) => {
              const isActive = hoveredEdgeKey === e.key || tappedEdgeKey === e.key;
              return (
                <g key={e.key}>
                  <path
                    d={e.d}
                    fill="none"
                    stroke={
                      isActive
                        ? e.kind === 'spouse'
                          ? '#B45309'
                          : '#1F5E4B'
                        : e.kind === 'spouse'
                          ? '#C9822B'
                          : '#9CA3AF'
                    }
                    strokeWidth={isActive ? 3.5 : e.kind === 'spouse' ? 2.5 : 1.75}
                    className="transition-colors"
                  />
                  {/* Wide transparent hit area for easy mouse hover & touch tap */}
                  <path
                    data-edge-hit="true"
                    d={e.d}
                    fill="none"
                    stroke="transparent"
                    strokeWidth={18}
                    style={{ pointerEvents: 'stroke', cursor: 'pointer' }}
                    onMouseEnter={() => setHoveredEdgeKey(e.key)}
                    onMouseLeave={() => setHoveredEdgeKey((cur) => (cur === e.key ? null : cur))}
                    onClick={(ev) => {
                      ev.stopPropagation();
                      setTappedEdgeKey((cur) => (cur === e.key ? null : e.key));
                    }}
                  />
                </g>
              );
            })}
          </svg>

          {/* Floating relationship label pill for hovered/tapped line */}
          {(() => {
            const activeKey = hoveredEdgeKey || tappedEdgeKey;
            const activeEdge = activeKey ? edges.find((e) => e.key === activeKey) : undefined;
            if (!activeEdge) return null;
            return (
              <div
                style={{
                  position: 'absolute',
                  left: activeEdge.midX,
                  top: activeEdge.midY,
                  transform: 'translate(-50%, -120%)',
                  zIndex: 30,
                }}
                className="pointer-events-none bg-ink/95 text-white px-3 py-1.5 rounded-xl shadow-lg text-center whitespace-nowrap border border-white/15"
              >
                <div className="text-xs font-semibold leading-tight">{activeEdge.label}</div>
                {activeEdge.sublabel && (
                  <div className="text-[11px] text-stone-300 mt-0.5 leading-tight">
                    {activeEdge.sublabel}
                  </div>
                )}
              </div>
            );
          })()}

          {/* Person cards + faded ellipsis branch expanders */}
          {nodes.map((node) => {
            const isSelected = node.id === selectedPersonId;
            const span = formatLifespan(node.person);
            const exp = !fullTree ? graph.expandable?.[node.id] : undefined;
            const borderTone = node.isRoot
              ? 'border-forest-600 ring-2 ring-forest-600/20'
              : isSelected
                ? 'border-amberwarm ring-2 ring-amberwarm/25'
                : 'border-stoneborder hover:border-forest-600/60';

            return (
              <React.Fragment key={node.id}>
                {/* Faded upward kinship line + ellipsis expander for hidden ancestors */}
                {exp?.ancestors && (
                  <div
                    style={{
                      position: 'absolute',
                      left: node.x + CARD_W / 2 - 18,
                      top: node.y - 44,
                      width: 36,
                      height: 44,
                    }}
                    className="flex flex-col items-center justify-end pointer-events-auto"
                  >
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onExpandPerson(node.id);
                      }}
                      title={`Expand ancestors of ${node.person.full_name}`}
                      className="w-8 h-5 rounded-full bg-white/90 hover:bg-forest-50 border border-stone-300/90 hover:border-forest-600 text-stone-500 hover:text-forest-700 flex items-center justify-center shadow-sm transition"
                    >
                      <MoreHorizontal className="w-4 h-4" />
                    </button>
                    <div
                      className="w-0.5 flex-1"
                      style={{
                        background:
                          'linear-gradient(to bottom, rgba(156, 163, 175, 0.25), rgba(156, 163, 175, 0.75))',
                      }}
                    />
                  </div>
                )}

                <div
                  tabIndex={0}
                  role="button"
                  aria-label={`${node.person.full_name} — drag or use arrow keys to reposition, press Enter for details`}
                  style={{
                    position: 'absolute',
                    left: node.x,
                    top: node.y,
                    width: CARD_W,
                    height: CARD_H,
                    zIndex: draggingNodeId === node.id ? 20 : 1,
                  }}
                  onMouseDown={(e) => {
                    if ((e.target as HTMLElement).closest('button')) return;
                    e.stopPropagation();
                    startNodeDrag(node.id, e.clientX, e.clientY);
                  }}
                  onTouchStart={(e) => {
                    if ((e.target as HTMLElement).closest('button')) return;
                    if (e.touches.length === 1) {
                      e.stopPropagation();
                      startNodeDrag(node.id, e.touches[0].clientX, e.touches[0].clientY);
                    }
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onSelectPerson(node.id);
                      return;
                    }
                    const step = e.shiftKey ? 48 : 16;
                    const cur = offsets[node.id] || { dx: 0, dy: 0 };
                    if (e.key === 'ArrowLeft') {
                      e.preventDefault();
                      updateOffset(node.id, cur.dx - step, cur.dy);
                    } else if (e.key === 'ArrowRight') {
                      e.preventDefault();
                      updateOffset(node.id, cur.dx + step, cur.dy);
                    } else if (e.key === 'ArrowUp') {
                      e.preventDefault();
                      updateOffset(node.id, cur.dx, cur.dy - step);
                    } else if (e.key === 'ArrowDown') {
                      e.preventDefault();
                      updateOffset(node.id, cur.dx, cur.dy + step);
                    }
                  }}
                  onClick={() => {
                    if (!dragRef.current.moved && !nodeDragRef.current.moved) {
                      onSelectPerson(node.id);
                    }
                    nodeDragRef.current.moved = false;
                  }}
                  className={`group bg-white rounded-xl border ${borderTone} ${
                    draggingNodeId === node.id
                      ? 'shadow-xl ring-2 ring-forest-600/35 cursor-grabbing'
                      : 'shadow-sm hover:shadow-md cursor-grab'
                  } transition-shadow px-3 py-2 flex items-center gap-2.5 focus:outline-none focus:ring-2 focus:ring-forest-600/50`}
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
                  <button
                    type="button"
                    onMouseDown={(e) => e.stopPropagation()}
                    onTouchStart={(e) => e.stopPropagation()}
                    onClick={(e) => {
                      e.stopPropagation();
                      onSelectPerson(node.id);
                    }}
                    title={`View details for ${node.person.full_name}`}
                    aria-label={`View details for ${node.person.full_name}`}
                    className="p-2 sm:p-1.5 rounded-lg bg-forest-50 text-forest-700 hover:bg-forest-100 shrink-0 transition"
                  >
                    <Info className="w-4 h-4 sm:w-3.5 sm:h-3.5" />
                  </button>
                </div>

                {/* Faded downward kinship line + ellipsis expander for hidden descendants/spouses */}
                {exp?.descendants && (
                  <div
                    style={{
                      position: 'absolute',
                      left: node.x + CARD_W / 2 - 18,
                      top: node.y + CARD_H,
                      width: 36,
                      height: 44,
                    }}
                    className="flex flex-col items-center justify-start pointer-events-auto"
                  >
                    <div
                      className="w-0.5 flex-1"
                      style={{
                        background:
                          'linear-gradient(to bottom, rgba(156, 163, 175, 0.75), rgba(156, 163, 175, 0.25))',
                      }}
                    />
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onExpandPerson(node.id);
                      }}
                      title={`Expand descendants & connections of ${node.person.full_name}`}
                      className="w-8 h-5 rounded-full bg-white/90 hover:bg-forest-50 border border-stone-300/90 hover:border-forest-600 text-stone-500 hover:text-forest-700 flex items-center justify-center shadow-sm transition"
                    >
                      <MoreHorizontal className="w-4 h-4" />
                    </button>
                  </div>
                )}
              </React.Fragment>
            );
          })}
        </div>
      </div>

      {/* Hint footer */}
      <div className="hidden sm:block absolute bottom-4 right-4 text-xs text-stone-500 bg-white/90 backdrop-blur border border-stoneborder rounded-lg px-3 py-1.5 shadow-sm">
        Drag cards (or use arrow keys) to arrange · Drag background to pan · Pinch or Ctrl+scroll to zoom
      </div>
    </div>
  );
}
