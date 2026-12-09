import { useEffect, useState } from "react";
import { api, Scenario, ScenarioResult } from "./api";
import { useI18n } from "./i18n";

export default function TestLab() {
  const { t } = useI18n();
  const [list, setList] = useState<Scenario[]>([]);
  const [res, setRes] = useState<Record<string, ScenarioResult>>({});
  const [busy, setBusy] = useState<string[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    api("/api/test/scenarios").then(setList);
    api("/api/test/results").then(setRes).catch(() => {});
  }, []);

  const runOne = async (id: string) => {
    setBusy((b) => [...b, id]);
    try { const r = await api<ScenarioResult>(`/api/test/scenarios/${id}/run`, { method: "POST", body: {} }); setRes((x) => ({ ...x, [id]: r })); setOpen(id); }
    finally { setBusy((b) => b.filter((x) => x !== id)); }
  };
  const runAll = async () => {
    setBusy(["ALL"]);
    try { const r = await api("/api/test/run-all", { method: "POST", body: {} }); const m: Record<string, ScenarioResult> = {};
      for (const x of r.results) m[x.id] = x; setRes((p) => ({ ...p, ...m })); }
    finally { setBusy([]); }
  };
  const p0 = list.filter((s) => s.priority === "P0" && s.id !== "S0");
  const passed = p0.filter((s) => res[s.id]?.passed).length;

  return (
    <div className="max-w-5xl mx-auto p-6 space-y-4">
      <div className="flex items-center gap-3 flex-wrap">
        <h2 className="text-xl text-light">{t("testLab")}</h2>
        <button className="btn btn-solid" disabled={busy.length > 0} onClick={runAll}>{busy[0] === "ALL" ? "…" : t("runAll")}</button>
        <button className="btn" disabled={busy.length > 0} onClick={() => runOne("S0")}>{busy.includes("S0") ? "…" : t("liveSmoke")}</button>
        <span className="text-sm text-ink2">P0: <span className={passed === p0.length ? "text-ok" : "text-warn"}>{passed}/{p0.length}</span></span>
        <span className="text-xs text-ink2">Each scenario runs in a fresh isolated database through the real API and harness.</span>
      </div>
      <div className="grid md:grid-cols-2 gap-3">
        {list.map((s) => {
          const r = res[s.id]; const b = busy.includes(s.id) || busy[0] === "ALL";
          return (
            <div key={s.id} className="card p-4" style={r ? { borderColor: r.passed ? "#63cda566" : "#e86d7899" } : undefined}>
              <div className="flex items-center gap-2">
                <span className="text-light">{s.id} · {s.name}</span>
                <span className="badge">{s.priority}</span>
                <span className={`badge ${s.planner_mode === "live" ? "badge-warn" : ""}`}>{r ? r.mode : s.planner_mode}</span>
                <span className="ms-auto">{r ? (r.passed ? <span className="text-ok">PASS</span> : <span className="text-err">FAIL</span>) : <span className="text-ink2 text-xs">—</span>}</span>
              </div>
              {r && <div className="text-[11px] text-ink2 mt-1">{r.durationMs} ms · tools: {r.tool_modes.join("/") || "–"}{r.model_id ? ` · ${r.model_id}` : ""}{r.latency_ms ? ` · ${r.latency_ms}ms` : ""}</div>}
              <div className="flex gap-2 mt-2">
                <button className="btn" disabled={busy.length > 0} onClick={() => runOne(s.id)}>{b ? "…" : t("run")}</button>
                {r && <button className="btn" onClick={() => setOpen(open === s.id ? null : s.id)}>{open === s.id ? "▲" : "▼"} {r.assertions.length}</button>}
              </div>
              {r && open === s.id && (
                <div className="mt-2 space-y-1" dir="ltr">
                  {r.assertions.map((a, i) => (
                    <div key={i} className="text-[11px]"><span className={a.passed ? "text-ok" : "text-err"}>{a.passed ? "✓" : "✗"}</span> {a.name}
                      {a.detail && <span className="text-ink2"> — {a.detail}</span>}</div>))}
                  <details className="text-[10px] text-ink2"><summary className="cursor-pointer text-gold">trace</summary>
                    {r.trace.map((x, i) => <div key={i} className="font-mono">{x.type} {x.tool || ""} {x.ms ? x.ms + "ms" : ""} {x.error || x.reason || ""}</div>)}</details>
                </div>)}
            </div>);
        })}
      </div>
    </div>
  );
}
