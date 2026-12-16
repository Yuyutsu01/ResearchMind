"use client";

import React, { useCallback, useEffect, useState } from "react";
import { GitCompare, Loader2, Network, RefreshCw, X } from "lucide-react";
import { KnowledgeGraphView, GraphEdge, GraphNode } from "./KnowledgeGraphView";

interface LibraryPaper {
  session_id: number;
  title: string;
  file_id: string | null;
  object_count: number;
  parsed: boolean;
}

interface ComparisonRow {
  dimension: string;
  entries: Record<string, string>;
}

interface Comparison {
  session_ids: number[];
  papers: { session_id: number; title: string; top_concepts: string[]; unique_concepts: string[]; sections_found: string[] }[];
  shared_concepts: string[];
  similarity: { a: number; b: number; score: number; shared: string[] }[];
  analysis: {
    overview?: string;
    comparison_matrix?: ComparisonRow[];
    agreements?: string[];
    disagreements?: string[];
    recommendation?: string;
  };
  analysis_source: "llm" | "heuristic";
  missing_session_ids?: number[];
}

interface Props {
  apiBase: string;
  currentSessionId: number | null;
  onClose: () => void;
}

const MAX_COMPARE = 5;

export const ResearchLibrary: React.FC<Props> = ({ apiBase, currentSessionId, onClose }) => {
  const [tab, setTab] = useState<"graph" | "compare">("graph");
  const [papers, setPapers] = useState<LibraryPaper[]>([]);
  const [papersError, setPapersError] = useState<string | null>(null);

  const [graph, setGraph] = useState<{ nodes: GraphNode[]; edges: GraphEdge[]; stats?: Record<string, number> } | null>(null);
  const [graphLoading, setGraphLoading] = useState(true);
  const [graphError, setGraphError] = useState<string | null>(null);

  const [selected, setSelected] = useState<number[]>(currentSessionId ? [currentSessionId] : []);
  const [focus, setFocus] = useState("");
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [comparing, setComparing] = useState(false);
  const [compareError, setCompareError] = useState<string | null>(null);

  const fetchJson = useCallback(async (path: string) => {
    const res = await fetch(`${apiBase}${path}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }, [apiBase]);

  const describe = (err: unknown) => (err instanceof Error ? err.message : String(err));

  const loadGraph = useCallback(async () => {
    setGraphLoading(true);
    setGraphError(null);
    try {
      const data = await fetchJson("/api/v1/knowledge-graph");
      setGraph(data.graph);
    } catch (err) {
      setGraphError(`Could not build the knowledge graph (${describe(err)}).`);
    } finally {
      setGraphLoading(false);
    }
  }, [fetchJson]);

  // Initial load: state is only set from the async callbacks
  useEffect(() => {
    let cancelled = false;
    fetchJson("/api/v1/papers")
      .then((data) => !cancelled && setPapers(data.papers || []))
      .catch((err) => !cancelled && setPapersError(`Could not load the paper library (${describe(err)}).`));
    fetchJson("/api/v1/knowledge-graph")
      .then((data) => !cancelled && setGraph(data.graph))
      .catch((err) => !cancelled && setGraphError(`Could not build the knowledge graph (${describe(err)}).`))
      .finally(() => !cancelled && setGraphLoading(false));
    return () => { cancelled = true; };
  }, [fetchJson]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const toggle = (id: number) => {
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length >= MAX_COMPARE ? prev : [...prev, id]
    );
  };

  const runCompare = async () => {
    setComparing(true);
    setCompareError(null);
    setComparison(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/compare`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_ids: selected, focus: focus.trim() || null }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      setComparison(data.comparison);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : String(err));
    } finally {
      setComparing(false);
    }
  };

  const titleOf = (id: number) => papers.find((p) => p.session_id === id)?.title || `Session ${id}`;
  const parsedPapers = papers.filter((p) => p.parsed);

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-6" onClick={onClose}>
      <div
        className="w-full max-w-6xl h-full max-h-[90vh] bg-[#121212] border border-white/10 rounded-lg shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Research library"
      >
        <div className="flex items-center justify-between px-5 h-14 border-b border-white/10 bg-[#1e1e1e] flex-shrink-0">
          <div className="flex items-center gap-1">
            <span className="font-bold text-sm tracking-wider text-white mr-4">RESEARCH LIBRARY</span>
            <TabButton active={tab === "graph"} onClick={() => setTab("graph")} icon={<Network size={14} />} label="Knowledge Graph" />
            <TabButton active={tab === "compare"} onClick={() => setTab("compare")} icon={<GitCompare size={14} />} label="Compare Papers" />
          </div>
          <button onClick={onClose} className="text-slate-400 hover:text-white p-1" aria-label="Close library">
            <X size={18} />
          </button>
        </div>

        {tab === "graph" && (
          <div className="flex-1 flex flex-col min-h-0">
            <div className="flex items-center justify-between px-5 py-2 text-xs text-slate-400 border-b border-white/5">
              <span>
                {graph?.stats
                  ? `${graph.stats.papers} papers · ${graph.stats.concepts} concepts · ${graph.stats.shared_concepts} shared`
                  : "Concepts recurring across your papers"}
              </span>
              <button onClick={loadGraph} className="flex items-center gap-1.5 hover:text-white" disabled={graphLoading}>
                <RefreshCw size={12} className={graphLoading ? "animate-spin" : ""} /> Refresh
              </button>
            </div>
            <div className="flex-1 min-h-0 p-2">
              {graphError ? (
                <div className="p-6 text-sm text-red-400">{graphError}</div>
              ) : graphLoading && !graph ? (
                <div className="flex items-center justify-center h-full text-slate-400 text-sm gap-2">
                  <Loader2 size={16} className="animate-spin" /> Building graph…
                </div>
              ) : graph ? (
                <KnowledgeGraphView nodes={graph.nodes} edges={graph.edges} currentSessionId={currentSessionId} />
              ) : null}
            </div>
          </div>
        )}

        {tab === "compare" && (
          <div className="flex-1 flex min-h-0">
            <aside className="w-72 flex-shrink-0 border-r border-white/10 flex flex-col">
              <div className="px-4 py-3 text-xs text-slate-400 border-b border-white/5">
                Pick 2–{MAX_COMPARE} papers ({selected.length} selected)
              </div>
              <div className="flex-1 overflow-y-auto">
                {papersError && <div className="p-4 text-xs text-red-400">{papersError}</div>}
                {!papersError && parsedPapers.length < 2 && (
                  <div className="p-4 text-xs text-slate-400">Upload at least two papers to compare them.</div>
                )}
                {parsedPapers.map((p) => {
                  const checked = selected.includes(p.session_id);
                  const disabled = !checked && selected.length >= MAX_COMPARE;
                  return (
                    <label
                      key={p.session_id}
                      className={`flex items-start gap-2 px-4 py-2.5 text-sm border-b border-white/5 cursor-pointer ${
                        checked ? "bg-blue-600/10" : "hover:bg-white/5"
                      } ${disabled ? "opacity-40 cursor-not-allowed" : ""}`}
                    >
                      <input type="checkbox" className="mt-1" checked={checked} disabled={disabled} onChange={() => toggle(p.session_id)} />
                      <span className="min-w-0">
                        <span className="block text-slate-100 truncate" title={p.title}>{p.title}</span>
                        <span className="block text-[11px] text-slate-500">
                          Session #{p.session_id}{p.session_id === currentSessionId ? " · open now" : ""}
                        </span>
                      </span>
                    </label>
                  );
                })}
              </div>
              <div className="p-4 border-t border-white/10 space-y-2">
                <input
                  value={focus}
                  onChange={(e) => setFocus(e.target.value)}
                  placeholder="Focus (optional), e.g. evaluation setup"
                  className="w-full bg-[#1e1e1e] border border-white/10 rounded px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
                />
                <button
                  onClick={runCompare}
                  disabled={selected.length < 2 || comparing}
                  className="w-full flex items-center justify-center gap-2 bg-[#1a73e8] hover:bg-[#1557b0] disabled:bg-slate-700 disabled:text-slate-400 text-white text-sm font-semibold rounded py-2"
                >
                  {comparing ? <Loader2 size={14} className="animate-spin" /> : <GitCompare size={14} />}
                  {comparing ? "Comparing…" : "Compare"}
                </button>
              </div>
            </aside>

            <section className="flex-1 overflow-y-auto p-6 text-sm text-slate-300">
              {compareError && <div className="text-red-400 mb-4">{compareError}</div>}
              {!comparison && !comparing && !compareError && (
                <div className="text-slate-500">Select papers on the left and press Compare.</div>
              )}
              {comparing && (
                <div className="flex items-center gap-2 text-slate-400"><Loader2 size={16} className="animate-spin" /> Analysing papers…</div>
              )}
              {comparison && <ComparisonReport comparison={comparison} titleOf={titleOf} />}
            </section>
          </div>
        )}
      </div>
    </div>
  );
};

const TabButton: React.FC<{ active: boolean; onClick: () => void; icon: React.ReactNode; label: string }> = ({ active, onClick, icon, label }) => (
  <button
    onClick={onClick}
    className={`flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold ${
      active ? "bg-blue-600/20 text-blue-300 border border-blue-600/30" : "text-slate-400 hover:text-white border border-transparent"
    }`}
  >
    {icon} {label}
  </button>
);

const ComparisonReport: React.FC<{ comparison: Comparison; titleOf: (id: number) => string }> = ({ comparison, titleOf }) => {
  const { analysis } = comparison;
  const titles = comparison.papers.map((p) => p.title);
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-2">
        <h2 className="text-lg font-bold text-white">Comparative analysis</h2>
        <span
          className={`text-[10px] uppercase font-bold px-2 py-0.5 rounded border ${
            comparison.analysis_source === "llm"
              ? "bg-green-600/15 text-green-400 border-green-600/30"
              : "bg-amber-600/15 text-amber-400 border-amber-600/30"
          }`}
          title={comparison.analysis_source === "llm" ? "Written by the configured LLM" : "Built from concept overlap and section openings (no LLM)"}
        >
          {comparison.analysis_source === "llm" ? "AI analysis" : "Heuristic summary"}
        </span>
      </div>

      {comparison.missing_session_ids && comparison.missing_session_ids.length > 0 && (
        <div className="text-amber-400 text-xs">
          Skipped sessions without parsed text: {comparison.missing_session_ids.join(", ")}
        </div>
      )}

      {analysis.overview && <p className="leading-relaxed">{analysis.overview}</p>}

      {analysis.comparison_matrix && analysis.comparison_matrix.length > 0 && (
        <div className="overflow-x-auto border border-white/10 rounded">
          <table className="w-full text-xs">
            <thead className="bg-[#1e1e1e] text-slate-200">
              <tr>
                <th className="text-left px-3 py-2 font-semibold w-40">Dimension</th>
                {titles.map((t) => <th key={t} className="text-left px-3 py-2 font-semibold">{t}</th>)}
              </tr>
            </thead>
            <tbody>
              {analysis.comparison_matrix.map((row) => (
                <tr key={row.dimension} className="border-t border-white/5 align-top">
                  <td className="px-3 py-2 font-semibold text-slate-200">{row.dimension}</td>
                  {titles.map((t) => <td key={t} className="px-3 py-2">{row.entries?.[t] ?? "—"}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <ListCard title="Agreements" items={analysis.agreements} empty="None identified." />
        <ListCard title="Disagreements" items={analysis.disagreements} empty="None identified." />
      </div>

      {analysis.recommendation && (
        <div className="border border-blue-600/30 bg-blue-600/10 rounded p-3">
          <div className="text-xs font-bold text-blue-300 mb-1">Recommendation</div>
          <div>{analysis.recommendation}</div>
        </div>
      )}

      <div>
        <h3 className="text-sm font-bold text-white mb-2">Shared concepts</h3>
        {comparison.shared_concepts.length === 0 ? (
          <div className="text-slate-500 text-xs">No concept recurs in every selected paper.</div>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {comparison.shared_concepts.slice(0, 30).map((c) => (
              <span key={c} className="text-[11px] px-2 py-0.5 rounded bg-amber-500/15 text-amber-300 border border-amber-500/25">{c}</span>
            ))}
          </div>
        )}
      </div>

      <div>
        <h3 className="text-sm font-bold text-white mb-2">Concept overlap</h3>
        <ul className="space-y-1 text-xs">
          {comparison.similarity.map((s) => (
            <li key={`${s.a}-${s.b}`} className="flex items-center gap-3">
              <span className="w-64 truncate">{titleOf(s.a)} ↔ {titleOf(s.b)}</span>
              <span className="flex-1 h-1.5 bg-white/5 rounded overflow-hidden">
                <span className="block h-full bg-[#35b6ff]" style={{ width: `${Math.round(s.score * 100)}%` }} />
              </span>
              <span className="w-10 text-right tabular-nums">{Math.round(s.score * 100)}%</span>
            </li>
          ))}
        </ul>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {comparison.papers.map((p) => (
          <div key={p.session_id} className="border border-white/10 rounded p-3">
            <div className="font-semibold text-white text-sm mb-1 truncate" title={p.title}>{p.title}</div>
            <div className="text-[11px] text-slate-500 mb-2">Sections matched: {p.sections_found.join(", ") || "none"}</div>
            <div className="text-[11px] text-slate-400">
              <span className="text-slate-300 font-semibold">Distinctive: </span>
              {p.unique_concepts.slice(0, 8).join(", ") || "—"}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
};

const ListCard: React.FC<{ title: string; items?: string[]; empty: string }> = ({ title, items, empty }) => (
  <div className="border border-white/10 rounded p-3">
    <div className="text-xs font-bold text-white mb-2">{title}</div>
    {items && items.length > 0 ? (
      <ul className="list-disc pl-4 space-y-1">{items.map((it, i) => <li key={i}>{it}</li>)}</ul>
    ) : (
      <div className="text-slate-500 text-xs">{empty}</div>
    )}
  </div>
);
