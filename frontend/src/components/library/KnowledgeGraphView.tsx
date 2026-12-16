"use client";

import React, { useMemo, useState } from "react";

export interface GraphNode {
  id: string;
  type: "paper" | "concept";
  label: string;
  session_id?: number;
  weight?: number;
  shared?: boolean;
  paper_ids?: number[];
}

export interface GraphEdge {
  source: string;
  target: string;
  type: "mentions" | "related";
  weight: number;
  shared_concepts?: string[];
}

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  width?: number;
  height?: number;
  currentSessionId?: number | null;
}

interface Positioned extends GraphNode {
  x: number;
  y: number;
  r: number;
}

/** Small deterministic force-directed layout (no animation, no dependencies). */
function layout(nodes: GraphNode[], edges: GraphEdge[], width: number, height: number): Positioned[] {
  const n = nodes.length;
  if (n === 0) return [];
  const idx = new Map(nodes.map((node, i) => [node.id, i]));
  const paperCount = nodes.filter((nd) => nd.type === "paper").length;
  const maxWeight = Math.max(1, ...nodes.map((nd) => nd.weight || 1));
  let paperOrder = 0;
  let conceptOrder = 0;

  const pos = nodes.map((node) => {
    // Papers start on an inner ring, concepts on an outer ring, so the result is stable
    const isPaper = node.type === "paper";
    const ring = isPaper ? Math.min(width, height) * 0.18 : Math.min(width, height) * 0.38;
    const count = isPaper ? paperCount : n - paperCount;
    const order = isPaper ? paperOrder++ : conceptOrder++;
    const angle = (2 * Math.PI * order) / Math.max(1, count) + (isPaper ? 0 : 0.3);
    return {
      ...node,
      x: width / 2 + ring * Math.cos(angle),
      y: height / 2 + ring * Math.sin(angle),
      r: isPaper ? 16 : 4 + 7 * Math.sqrt((node.weight || 1) / maxWeight),
    };
  });

  const links = edges
    .map((e) => ({ s: idx.get(e.source), t: idx.get(e.target), type: e.type }))
    .filter((l): l is { s: number; t: number; type: GraphEdge["type"] } => l.s !== undefined && l.t !== undefined);

  const iterations = 260;
  for (let it = 0; it < iterations; it++) {
    const cooling = 1 - it / iterations;
    const fx = new Array(n).fill(0);
    const fy = new Array(n).fill(0);

    // Repulsion between every pair
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) {
        let dx = pos[i].x - pos[j].x;
        let dy = pos[i].y - pos[j].y;
        let d2 = dx * dx + dy * dy;
        if (d2 < 0.01) { dx = 0.1 * (i - j); dy = 0.1; d2 = 0.02; }
        const force = 2200 / d2;
        const d = Math.sqrt(d2);
        fx[i] += (dx / d) * force; fy[i] += (dy / d) * force;
        fx[j] -= (dx / d) * force; fy[j] -= (dy / d) * force;
      }
    }
    // Springs along edges
    for (const l of links) {
      const dx = pos[l.t].x - pos[l.s].x;
      const dy = pos[l.t].y - pos[l.s].y;
      const d = Math.sqrt(dx * dx + dy * dy) || 0.01;
      const rest = l.type === "related" ? 220 : 90;
      const k = l.type === "related" ? 0.02 : 0.05;
      const force = k * (d - rest);
      fx[l.s] += (dx / d) * force; fy[l.s] += (dy / d) * force;
      fx[l.t] -= (dx / d) * force; fy[l.t] -= (dy / d) * force;
    }
    // Gentle pull to the centre, then move
    for (let i = 0; i < n; i++) {
      fx[i] += (width / 2 - pos[i].x) * 0.01;
      fy[i] += (height / 2 - pos[i].y) * 0.01;
      const step = 8 * cooling;
      const mag = Math.sqrt(fx[i] * fx[i] + fy[i] * fy[i]) || 1;
      pos[i].x += (fx[i] / mag) * Math.min(step, mag);
      pos[i].y += (fy[i] / mag) * Math.min(step, mag);
      pos[i].x = Math.max(pos[i].r + 4, Math.min(width - pos[i].r - 4, pos[i].x));
      pos[i].y = Math.max(pos[i].r + 4, Math.min(height - pos[i].r - 4, pos[i].y));
    }
  }
  return pos;
}

const truncate = (s: string, max: number) => (s.length > max ? `${s.slice(0, max - 1)}…` : s);

export const KnowledgeGraphView: React.FC<Props> = ({ nodes, edges, width = 900, height = 560, currentSessionId }) => {
  const [hovered, setHovered] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string | null>(null);
  const focus = pinned || hovered;

  const positioned = useMemo(() => layout(nodes, edges, width, height), [nodes, edges, width, height]);
  const byId = useMemo(() => new Map(positioned.map((p) => [p.id, p])), [positioned]);

  const neighbours = useMemo(() => {
    if (!focus) return null;
    const set = new Set<string>([focus]);
    edges.forEach((e) => {
      if (e.source === focus) set.add(e.target);
      if (e.target === focus) set.add(e.source);
    });
    return set;
  }, [focus, edges]);

  const focusNode = focus ? byId.get(focus) : null;

  if (nodes.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-sm text-slate-400">
        No parsed papers yet. Upload papers to build the knowledge graph.
      </div>
    );
  }

  return (
    <div className="relative w-full h-full">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="w-full h-full"
        role="img"
        aria-label="Cross-paper knowledge graph"
        onClick={() => setPinned(null)}
      >
        {edges.map((e, i) => {
          const s = byId.get(e.source);
          const t = byId.get(e.target);
          if (!s || !t) return null;
          const active = !neighbours || (neighbours.has(e.source) && neighbours.has(e.target));
          const related = e.type === "related";
          return (
            <line
              key={`${e.source}-${e.target}-${i}`}
              x1={s.x} y1={s.y} x2={t.x} y2={t.y}
              stroke={related ? "#35b6ff" : "#94a3b8"}
              strokeWidth={related ? 1 + 6 * e.weight : 1}
              strokeDasharray={related ? "6 4" : undefined}
              strokeOpacity={active ? (related ? 0.7 : 0.25) : 0.05}
            />
          );
        })}
        {positioned.map((p) => {
          const active = !neighbours || neighbours.has(p.id);
          const isPaper = p.type === "paper";
          const isCurrent = isPaper && currentSessionId != null && p.session_id === currentSessionId;
          const fill = isPaper ? (isCurrent ? "#1a73e8" : "#3b4a6b") : p.shared ? "#f9ab00" : "#64748b";
          const showLabel = isPaper || p.shared || focus === p.id || (neighbours?.has(p.id) ?? false);
          return (
            <g
              key={p.id}
              opacity={active ? 1 : 0.15}
              onMouseEnter={() => setHovered(p.id)}
              onMouseLeave={() => setHovered(null)}
              onClick={(ev) => { ev.stopPropagation(); setPinned(pinned === p.id ? null : p.id); }}
              className="cursor-pointer"
            >
              <circle cx={p.x} cy={p.y} r={p.r} fill={fill} stroke={isPaper ? "#e2e8f0" : "none"} strokeWidth={isPaper ? 1.5 : 0} />
              {showLabel && (
                <text
                  x={p.x}
                  y={p.y + p.r + 12}
                  textAnchor="middle"
                  fontSize={isPaper ? 12 : 10}
                  fontWeight={isPaper ? 700 : 500}
                  fill={isPaper ? "#f1f5f9" : "#cbd5e1"}
                  style={{ pointerEvents: "none", paintOrder: "stroke", stroke: "#121212", strokeWidth: 3 }}
                >
                  {truncate(p.label, isPaper ? 34 : 26)}
                </text>
              )}
            </g>
          );
        })}
      </svg>

      <div className="absolute left-3 bottom-3 flex flex-wrap gap-3 text-[11px] text-slate-400 bg-[#1e1e1e]/90 border border-white/10 rounded px-3 py-2">
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-[#3b4a6b] border border-slate-200" />Paper</span>
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-[#f9ab00]" />Shared concept</span>
        <span className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full bg-[#64748b]" />Concept in one paper</span>
        <span className="flex items-center gap-1.5"><span className="w-5 border-t-2 border-dashed border-[#35b6ff]" />Related papers</span>
      </div>

      {focusNode && (
        <div className="absolute right-3 top-3 max-w-[260px] text-xs bg-[#1e1e1e]/95 border border-white/10 rounded px-3 py-2 text-slate-300">
          <div className="font-bold text-white mb-1">{focusNode.label}</div>
          {focusNode.type === "paper" ? (
            <div>Session #{focusNode.session_id} · {Math.max(0, (neighbours?.size || 1) - 1)} linked nodes</div>
          ) : (
            <div>
              Mentioned {focusNode.weight} times in {focusNode.paper_ids?.length || 1} paper
              {(focusNode.paper_ids?.length || 1) > 1 ? "s" : ""}
            </div>
          )}
          {pinned ? <div className="mt-1 text-slate-500">Click empty space to unpin</div> : <div className="mt-1 text-slate-500">Click to pin</div>}
        </div>
      )}
    </div>
  );
};
