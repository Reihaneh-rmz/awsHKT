import { useEffect, useState } from "react";
import { api, Approval } from "./api";
import { useI18n } from "./i18n";

export function ApprovalModal({ caseId, approval, onClose, onDone }: { caseId: string; approval: Approval; onClose: () => void; onDone: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState("");
  const decide = async (decision: "approve" | "reject") => {
    setBusy(true); setErr("");
    try { const r = await api(`/api/cases/${caseId}/approvals`, { body: { approval_id: approval.id, decision } }); setRes(r); }
    catch (e: any) { setErr(e.message); }
    setBusy(false);
  };
  const ref = res?.submission?.result?.data?.reference;
  return (
    <div className="fixed inset-0 bg-black/70 z-50 flex items-center justify-center p-4" role="dialog" aria-modal>
      <div className="card w-[min(640px,96vw)] p-5 space-y-3 shadow-[0_0_40px_rgba(212,175,103,.2)]">
        <div className="flex items-center gap-2"><h3 className="text-light text-lg">{t("approvalTitle")}</h3><span className="badge">{t("synthetic")}</span></div>
        <pre dir="ltr" className="card-el p-3 text-[12px] overflow-auto max-h-64 text-ink font-mono">{JSON.stringify(approval.payload, Object.keys(approval.payload).sort(), 2)}</pre>
        <div className="text-xs"><div className="text-ink2">{t("payloadHash")}</div>
          <code dir="ltr" className="text-gold break-all">{approval.payload_hash}</code></div>
        <div className="text-xs text-warn">{t("approvalNote")}</div>
        {res?.decision === "approved" && (
          <div className="card-el p-3 text-ok text-sm">✓ {t("gov.SUBMITTED_SIMULATED")} · {res.case.government_status}{ref ? ` · ${ref}` : ""}
            {res.submission?.status === "blocked" && <span className="text-err"> {res.submission?.result?.errorCode}</span>}</div>)}
        {res?.decision === "rejected" && <div className="card-el p-3 text-warn text-sm">{t("reject")} ✓ — final for this payload hash</div>}
        {err && <div className="text-err text-xs">{err}</div>}
        <div className="flex gap-2 justify-end">
          {!res && <><button className="btn" disabled={busy} onClick={() => decide("reject")}>{t("reject")}</button>
            <button className="btn btn-solid" disabled={busy} onClick={() => decide("approve")}>{t("approve")}</button></>}
          {res ? <button className="btn btn-solid" onClick={onDone}>{t("close")}</button> : <button className="btn" onClick={onClose}>{t("close")}</button>}
        </div>
      </div>
    </div>
  );
}

export function PrivacyDrawer({ caseId, onClose }: { caseId: string; onClose: () => void }) {
  const { t } = useI18n();
  const [d, setD] = useState<any>(null);
  useEffect(() => { api(`/api/cases/${caseId}/privacy`).then(setD); }, [caseId]);
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/50" onClick={onClose}>
      <div className="w-[min(520px,96vw)] h-full bg-surface border-s border-gold/30 p-4 overflow-y-auto scroll space-y-4" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center"><h3 className="text-light text-lg">🛡 {t("privacy")}</h3><button className="btn" onClick={onClose}>{t("close")}</button></div>
        {!d && <div className="text-ink2">…</div>}
        {d && <>
          <ul className="text-xs text-ink2 list-disc ps-5">{d.rules.map((r: string) => <li key={r}>{r}</li>)}</ul>
          <div className="text-sm text-gold">{t("modelSaw")}</div>
          {d.documents.map((doc: any) => (
            <div key={doc.id} className="card-el p-3">
              <div className="text-light text-sm mb-1">{doc.id} <span className="text-ink2 text-xs">({doc.type})</span></div>
              <table className="w-full text-xs" dir="ltr"><tbody>
                {doc.fields.map((f: any) => (
                  <tr key={f.key} className="border-t border-white/5">
                    <td className="py-1 text-ink2">{f.key}</td>
                    <td className="font-mono text-ink">{String(f.preview)}</td>
                    <td className={`text-end ${f.sent_to_model ? "text-ok" : "text-warn"}`}>{f.sent_to_model ? t("sent") : t("withheld")}</td>
                  </tr>))}
              </tbody></table>
            </div>))}
          <div className="text-sm text-err">{t("blocked")} ({d.blocked_instructions.length})</div>
          {d.blocked_instructions.length === 0 && <div className="text-xs text-ink2">—</div>}
          {d.blocked_instructions.map((b: any, i: number) => (
            <div key={i} className="card-el p-3 border-err/50 text-xs" style={{ borderColor: "#e86d7899" }}>
              <div className="text-err mb-1">⛔ {b.document_id} · field “{b.field}” — {b.action}</div>
              <code dir="ltr" className="text-ink2 break-words">{b.instruction}</code></div>))}
          <details className="text-xs"><summary className="cursor-pointer text-gold">Model-context log ({d.context_entries_total} entries, last {d.model_context.length})</summary>
            {d.model_context.map((m: any, i: number) => (
              <pre key={i} dir="ltr" className="card-el p-2 mt-2 overflow-auto max-h-40 text-[10px] text-ink2 whitespace-pre-wrap break-words">[{m.kind} · {m.run_id} · step {m.step}]{"\n"}{m.content}</pre>))}
          </details>
        </>}
      </div>
    </div>
  );
}
