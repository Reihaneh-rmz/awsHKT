import { useCallback, useEffect, useRef, useState } from "react";
import { api, blobUrl, streamEvents, CaseView as CV, Doc, Evt } from "./api";
import { useI18n } from "./i18n";
import Globe, { GlobeState } from "./Globe";
import { ApprovalModal, PrivacyDrawer } from "./Modals";

const COLOR = { green: "#63cda5", amber: "#e8b65c", red: "#e86d78" } as const;

function describe(e: Evt): { icon: string; tone: string; text: string } {
  const p = e.payload || {};
  const s = p.summary || {};
  switch (e.type) {
    case "tool.started": return { icon: "▶", tone: "text-ink2", text: `${p.tool} ${p.args && Object.keys(p.args).length ? JSON.stringify(p.args).slice(0, 60) : ""}` };
    case "tool.completed": {
      let extra = "";
      if (p.tool === "check_requirements") extra = s.requirements?.map((r: any) => `${r.id} ${r.status}`).join(" · ");
      else if (p.tool === "reassess_case") extra = `invalidated ${s.invalidated_tasks?.join(",") || "–"} · kept ${s.unchanged_tasks?.join(",") || "–"} · ${s.readiness?.done}/${s.readiness?.total}`;
      else if (p.tool === "extract_document") extra = `${s.document_id}${s.missing_fields?.length ? " · missing: " + s.missing_fields.join(",") : ""}${s.untrusted_instructions_blocked ? " · blocked instruction" : ""}`;
      else if (p.tool === "check_document_consistency") extra = `name match: ${String(s.match)}`;
      else if (p.tool === "prepare_communication") extra = `draft ${s.channel} · send ${s.send_enabled ? "on" : "disabled"}`;
      else if (p.tool === "get_masked_document_fields") extra = `${s.document_id} · ${Object.keys(s.fields || {}).length} masked field(s) · ${s.fields_withheld} withheld`;
      else if (p.tool === "request_approval") extra = `hash ${String(s.payload_hash).slice(0, 12)}…`;
      return { icon: "✓", tone: "text-ok", text: `${p.tool} · ${p.mode} · ${p.durationMs}ms${extra ? " — " + extra : ""}` };
    }
    case "tool.failed": return { icon: "✗", tone: "text-err", text: `${p.tool} failed: ${p.errorCode}${p.retryable ? " (retryable)" : ""}` };
    case "tool.retry": return { icon: "↻", tone: "text-warn", text: `retry ${p.tool} · attempt ${p.attempt}` };
    case "plan.updated": return { icon: "◆", tone: "text-light", text: `plan updated · re-checked ${p.invalidated_tasks?.join(", ")} · kept ${p.unchanged_tasks?.join(", ")} · readiness ${p.readiness?.done}/${p.readiness?.total}` };
    case "case.updated": return { icon: "●", tone: "text-gold", text: `case ${p.state ? "→ " + p.state : p.reason || "updated"}${p.readiness ? ` · ${p.readiness.done}/${p.readiness.total}` : ""}` };
    case "approval.required": return { icon: "⏸", tone: "text-warn", text: `approval required · hash ${String(p.payload_hash).slice(0, 12)}…` };
    case "agent.completed": return { icon: "■", tone: "text-ok", text: `agent ${p.status} · ${p.mode}${p.model_id ? " · " + p.model_id : ""}${p.summary ? " — " + p.summary : ""}` };
    case "agent.stopped": return { icon: "■", tone: "text-err", text: `agent stopped: ${p.reason}` };
    default: return { icon: "·", tone: "text-ink2", text: e.type };
  }
}

function useBlob(path: string | null) {
  const [u, setU] = useState<string | null>(null);
  useEffect(() => { let on = true; setU(null); if (path) blobUrl(path).then((x) => on && setU(x)).catch(() => {}); return () => { on = false; }; }, [path]);
  return u;
}

function DocViewer({ caseId, doc }: { caseId: string; doc: Doc }) {
  const { t } = useI18n();
  const img = useBlob(doc.has_image && doc.extracted ? `/api/cases/${caseId}/documents/${doc.id}/image` : doc.has_image ? `/api/cases/${caseId}/documents/${doc.id}/image` : null);
  return (
    <div className="grid md:grid-cols-[minmax(0,1fr)_minmax(0,260px)] gap-3">
      <div className="card-el p-2">
        {doc.has_image ? (
          <div className="relative w-full select-none" style={{ lineHeight: 0 }}>
            {img && <img src={img} alt={doc.id} className="w-full rounded" />}
            {doc.extracted && doc.fields.filter((f) => f.box).map((f) => {
              const [l, tp, w, h] = f.box!; const col = COLOR[f.status];
              return (
                <div key={f.key} className="absolute" style={{ left: `${l * 100}%`, top: `${tp * 100}%`, width: `${w * 100}%`, height: `${h * 100}%`,
                  border: `2px solid ${col}`, borderRadius: 4, background: `${col}22`, boxShadow: `0 0 8px ${col}66` }}>
                  <span className="absolute -top-4 start-0 text-[10px] px-1 rounded" style={{ background: col, color: "#000", lineHeight: "14px" }}>
                    {t("field." + f.key)} {f.status === "red" ? "✗" : f.status === "amber" ? "!" : "✓"}{f.note ? ` · ${f.note}` : ""}
                  </span>
                </div>);
            })}
          </div>
        ) : <div className="text-ink2 text-sm p-8 text-center">{t("noImage")}</div>}
        {doc.extracted && <div className="text-[10px] text-ink2 mt-2 flex gap-2">
          <span className="badge">{doc.mode}</span><span className="badge">{doc.box_source}</span>{doc.synthetic && <span className="badge">{t("synthetic")}</span>}</div>}
      </div>
      <div className="space-y-2 text-sm">
        {!doc.extracted && <div className="text-ink2">{t("noDoc")}</div>}
        {doc.fields.map((f) => (
          <div key={f.key} className="flex justify-between gap-2 border-b border-white/5 pb-1">
            <span className="text-ink2">{t("field." + f.key)}</span>
            <span style={{ color: COLOR[f.status] }}>{f.status === "red" ? "✗ " : f.status === "amber" ? "! " : "✓ "}{f.value ?? f.note}</span>
          </div>))}
        {doc.missing_fields.length > 0 && (
          <div className="card-el p-2"><div className="text-warn text-xs mb-1">{t("missing")} (no coordinates)</div>
            {doc.missing_fields.map((f) => <div key={f.key} className="text-xs text-ink2">{t("field." + f.key)}: {String(f.value ?? f.note)}</div>)}</div>)}
      </div>
    </div>
  );
}

export default function CaseView({ id, autoRun, planner, cfg }: { id: string; autoRun?: boolean; planner: string; cfg: any }) {
  const { t, lang } = useI18n();
  const [c, setC] = useState<CV | null>(null);
  const [events, setEvents] = useState<Evt[]>([]);
  const [sel, setSel] = useState<string>("degree");
  const [running, setRunning] = useState(false);
  const [err, setErr] = useState("");
  const [modal, setModal] = useState(false);
  const [modalA, setModalA] = useState<any>(null);
  const [priv, setPriv] = useState(false);
  const feedRef = useRef<HTMLDivElement>(null);
  const timer = useRef<number>();
  const started = useRef(false);

  const refresh = useCallback(() => api<CV>(`/api/cases/${id}`).then(setC).catch((e) => setErr(e.message)), [id]);
  const scheduleRefresh = useCallback(() => { window.clearTimeout(timer.current); timer.current = window.setTimeout(refresh, 120); }, [refresh]);

  useEffect(() => { refresh(); return streamEvents(id, (e) => {
    setEvents((p) => (p.some((x) => x.seq === e.seq) ? p : [...p, e]));
    if (e.type === "agent.completed" || e.type === "agent.stopped") setRunning(false);
    if (e.type === "approval.required") { setModalA({ id: e.payload.approval_id, status: "pending", payload: e.payload.payload, payload_hash: e.payload.payload_hash, approved_by: null }); setModal(true); }
    scheduleRefresh();
  }); }, [id]);
  useEffect(() => { feedRef.current?.scrollTo({ top: 1e9, behavior: "smooth" }); }, [events.length]);

  const run = useCallback(async (intent: "analyze" | "submit") => {
    setErr(""); setRunning(true);
    try { await api(`/api/cases/${id}/agent/run`, { body: { planner, intent } }); }
    catch (e: any) { setErr(e.message); setRunning(false); }
  }, [id, planner]);

  useEffect(() => { if (autoRun && !started.current) { started.current = true; run("analyze"); } }, [autoRun, run]);

  const upload = async () => {
    setErr("");
    try { await api(`/api/cases/${id}/documents`, { body: { fixture_id: "gpa-letter" } }); setSel("gpa-letter"); await refresh(); run("analyze"); }
    catch (e: any) { setErr(e.message); }
  };

  if (!c) return <div className="p-8 text-ink2">{err || "…"}</div>;
  const hasGpa = c.documents.some((d) => d.id === "gpa-letter");
  const pending = c.approvals.find((a) => a.status === "pending");
  const last = events[events.length - 1];
  const gs: GlobeState = last?.type === "agent.stopped" && !running ? "ERROR" : running ? (last?.type === "tool.started" ? "EXECUTING" : "THINKING")
    : c.state === "SUBMITTED_SIMULATED" ? "COMPLETED" : ["ACTION_REQUIRED", "READY_FOR_REVIEW", "WAITING_FOR_APPROVAL", "WAITING_FOR_USER"].includes(c.state) ? "WAITING_FOR_USER" : "IDLE";
  const doc = c.documents.find((d) => d.id === sel) || c.documents[0];
  const pct = Math.round((c.readiness.done / c.readiness.total) * 100);
  const stateTone = c.state === "SUBMITTED_SIMULATED" ? "badge-ok" : c.state === "ACTION_REQUIRED" ? "badge-warn" : "";
  const r3 = c.requirements.find((r) => r.status !== "pass");
  const draft = c.drafts[0];

  return (
    <div className="p-4 grid gap-4 lg:grid-cols-[250px_minmax(0,1fr)_340px] items-start">
      {/* LEFT: roadmap */}
      <aside className="card p-4 space-y-3">
        <div className="flex items-center gap-3"><Globe state={gs} size={72} />
          <div><div className="text-light text-sm leading-tight">{c.goal}</div><div className="text-[11px] text-ink2">{c.id} · {c.service_id}</div></div></div>
        <div className="flex flex-wrap gap-1">
          <span className={`badge ${stateTone}`}>{t("state." + c.state)}</span>
          <span className={`badge ${c.government_status === "SUBMITTED_SIMULATED" ? "badge-ok" : ""}`}>{t("gov." + c.government_status)}</span>
          <span className="badge">{t("nationality")}: {c.nationality}</span>
        </div>
        <div>
          <div className="flex justify-between text-xs text-ink2"><span>{t("readiness")}</span><span className="text-light">{c.readiness.done}/{c.readiness.total}</span></div>
          <div className="h-2 bg-elevated rounded mt-1"><div className="h-2 rounded bg-gold transition-all duration-700" style={{ width: pct + "%" }} /></div>
        </div>
        <div className="text-[11px] text-ink2">{t("expiry")}: {c.deadline.visa_expiry_date} · <span className="text-warn">{c.deadline.days_remaining} {t("deadline")}</span>
          <div className="badge badge-warn inline-block ms-1">{t("simClock")}</div></div>
        <div className="text-xs text-ink2 pt-1">{t("roadmap")}</div>
        <ol className="space-y-2">
          {c.tasks.map((k) => (
            <li key={k.id} className="flex items-start gap-2 text-sm">
              <span className={`mt-0.5 w-4 h-4 rounded-full text-[10px] flex items-center justify-center ${k.status === "done" ? "bg-ok text-black" : k.status === "ready" ? "bg-gold text-black pulse" : "border border-err text-err"}`}>
                {k.status === "done" ? "✓" : k.status === "ready" ? "●" : "!"}</span>
              <span className="flex-1"><span className="text-ink">{k.id} {t("task." + k.id)}</span>
                <span className="block text-[10px] text-ink2">{t("status." + k.status)} · ⇠ {k.depends_on.join(",")}</span></span>
            </li>))}
        </ol>
      </aside>

      {/* CENTER: documents */}
      <section className="space-y-3 min-w-0">
        <div className="flex flex-wrap gap-2 items-center">
          <button className="btn btn-solid" disabled={running} onClick={() => run("analyze")}>{running ? "…" : t("runAgent")}</button>
          {!hasGpa && <button className="btn" disabled={running} onClick={upload}>⬆ {t("upload")}</button>}
          {c.state === "READY_FOR_REVIEW" && <button className="btn btn-solid" disabled={running} onClick={() => run("submit")}>{t("prepare")}</button>}
          {pending && <button className="btn btn-solid pulse" onClick={() => { setModalA(pending); setModal(true); }}>{t("reviewApproval")}</button>}
          <button className="btn" onClick={() => setPriv(true)}>🛡 {t("privacy")}</button>
          <span className="badge">{planner === "live" ? "LIVE · Bedrock" : "SCRIPTED"}</span>
          {err && <span className="text-err text-xs">{err}</span>}
        </div>
        <div className="card p-4">
          <div className="flex items-center gap-2 mb-2"><span className="text-light text-sm">☑ {t("checklist")}</span>
            <span className="badge">{t("syntheticFixture")}</span>
            <span className="text-[11px] text-ink2 ms-auto">{c.checklist.filter((x) => x.status === "pass").length}/{c.checklist.length}</span></div>
          <ul className="space-y-1.5">
            {c.checklist.map((x) => (
              <li key={x.id} className="flex items-start gap-2 text-sm">
                <span className={x.status === "pass" ? "text-ok" : x.status === "pending" ? "text-ink2" : x.status === "flag" ? "text-warn" : "text-err"}>
                  {x.status === "pass" ? "✓" : x.status === "pending" ? "○" : x.status === "flag" ? "!" : "✗"}</span>
                <span className="flex-1"><span className="text-ink">{x.id} · {t("req." + x.id)}</span>
                  <span className="block text-[11px] text-ink2">{t("needs")}: {x.needs}</span>
                  {x.missing && <span className={`block text-[11px] ${x.status === "pending" ? "text-ink2" : "text-err"}`}>{t("missingLabel")}: {x.missing}</span>}</span>
              </li>))}
          </ul>
        </div>
        <div className="card p-3">
          <div className="flex gap-2 mb-3 flex-wrap">
            {c.documents.map((d) => (
              <button key={d.id} onClick={() => setSel(d.id)} className={`px-3 py-1 rounded-lg text-sm border ${d.id === (doc?.id) ? "border-gold text-light bg-elevated" : "border-white/10 text-ink2"}`}>
                {t("doc." + d.id)} {d.synthetic && <span className="badge ms-1">{t("synthetic")}</span>}</button>))}
          </div>
          {doc && <DocViewer caseId={c.id} doc={doc} />}
        </div>
        {c.requirements.filter((r) => r.status !== "pass").map((r) => (
          <div key={r.id} className="card p-4 border-err/40" style={{ borderColor: r.status === "flag" ? "#e8b65c88" : "#e86d7888" }}>
            <div className="flex items-center gap-2 mb-1">
              <span className={`badge ${r.status === "flag" ? "badge-warn" : "badge-err"}`}>{r.id} · {r.status}</span>
              <span className="text-light">{t("req." + r.id)}</span><span className="badge">{t("syntheticFixture")}</span></div>
            <div className="text-xs text-ink2">{t("citation")}: {r.id} — {r.source}{r.min_gpa ? ` · min GPA ${r.min_gpa}` : ""}</div>
            <div className="mt-2 text-sm"><span className="text-gold">{t("resolution")}: </span>{lang === "ar" && t("res." + r.id + "." + r.reason) !== "res." + r.id + "." + r.reason ? t("res." + r.id + "." + r.reason) : r.resolution}</div>
          </div>))}
        {draft && (
          <div className="card p-4">
            <div className="flex items-center gap-2 mb-2"><span className="text-light text-sm">✉ {t("draft")}</span><span className="badge">{draft.recipient}</span><span className="badge">{t("synthetic")}</span></div>
            <div className="text-sm text-gold mb-1">{draft.subject}</div>
            <pre className="whitespace-pre-wrap text-sm text-ink2 font-sans" dir="auto">{draft.body}</pre>
            <div className="mt-2 flex items-center gap-2"><button className="btn" disabled title={draft.reason}>{t("send")}</button>
              <span className="text-xs text-warn">{t("sendDisabled")}</span></div>
          </div>)}
        {r3 === undefined && c.requirements.length > 0 && <div className="text-xs text-ok">✓ R1–R4</div>}
      </section>

      {/* RIGHT: activity feed */}
      <aside className="card p-3 flex flex-col lg:sticky lg:top-3" style={{ maxHeight: "calc(100vh - 110px)" }}>
        <div className="flex items-center justify-between mb-2"><span className="text-light text-sm">{t("activity")}</span>
          {running && <span className="badge pulse">LIVE</span>}</div>
        <div ref={feedRef} className="scroll overflow-y-auto space-y-1.5 flex-1 pe-1" dir="ltr">
          {events.filter((e) => e.type !== "tool.started" || true).map((e) => {
            const d = describe(e);
            return <div key={e.seq} className={`text-[11px] font-mono leading-snug ${d.tone}`}><span className="me-1">{d.icon}</span>{d.text}</div>;
          })}
          {events.length === 0 && <div className="text-ink2 text-xs">…</div>}
        </div>
        {c.runs.length > 0 && <div className="text-[10px] text-ink2 pt-2 border-t border-white/10 mt-2">
          last run: {c.runs[c.runs.length - 1].mode}{c.runs[c.runs.length - 1].model_id ? " · " + c.runs[c.runs.length - 1].model_id : ""} · {c.runs[c.runs.length - 1].status}
          {c.runs[c.runs.length - 1].reason ? " (" + c.runs[c.runs.length - 1].reason + ")" : ""}</div>}
      </aside>

      {modal && (modalA || pending) && <ApprovalModal caseId={c.id} approval={modalA || pending!} onClose={() => { setModal(false); setModalA(null); }} onDone={() => { setModal(false); setModalA(null); refresh(); }} />}
      {priv && <PrivacyDrawer caseId={c.id} onClose={() => setPriv(false)} />}
    </div>
  );
}
