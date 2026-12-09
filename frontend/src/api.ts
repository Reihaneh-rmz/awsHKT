export type Box = [number, number, number, number];
export interface Field { key: string; value: string | number | null; status: "green" | "amber" | "red"; note: string | null; box: Box | null }
export interface Doc {
  id: string; type: string; extracted: boolean; mode?: string; box_source?: string; synthetic: boolean;
  has_image: boolean; fields: Field[]; missing_fields: Field[]; blocked: { field: string; instruction: string }[];
}
export interface Task { id: string; title: string; status: string; depends_on: string[]; updated_at: string }
export interface Req {
  id: string; text: string; status: "pass" | "fail" | "flag"; reason: string | null; min_gpa?: number;
  observed_gpa?: number; source: string; synthetic: boolean; resolution: string | null;
}
export interface Draft { id: string; channel: string; recipient: string; subject: string; body: string; send_enabled: boolean; reason: string }
export interface Approval { id: string; status: string; payload_hash: string; payload: Record<string, unknown>; approved_by: string | null }
export interface CaseView {
  id: string; goal: string; service_id: string; state: string; government_status: string; nationality: string;
  language: string; readiness: { done: number; total: number };
  deadline: { simulated_clock: string; label: string; visa_expiry_date: string; days_remaining: number };
  tasks: Task[]; requirements: Req[];
  checklist: { id: string; text: string; needs: string; status: string; missing: string | null }[]; documents: Doc[]; drafts: Draft[]; approvals: Approval[];
  runs: { id: string; mode: string; model_id: string | null; status: string; reason: string | null }[];
  provider: { name: string; verified_contact: boolean }; running: boolean;
}
export interface Evt { seq: number; event_id: string; run_id: string | null; ts: string; type: string; payload: any }
export interface Scenario { id: string; name: string; priority: string; planner_mode: string }
export interface ScenarioResult {
  id: string; name: string; mode: string; passed: boolean; durationMs: number; tool_modes: string[];
  assertions: { name: string; passed: boolean; detail: string }[]; trace: any[]; model_id?: string; latency_ms?: number;
}

let user = "u1";
export const setUser = (u: string) => { user = u; };
export const getUser = () => user;

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown } = {}): Promise<T> {
  const r = await fetch(path, {
    method: opts.method || (opts.body ? "POST" : "GET"),
    headers: { "X-Demo-User": user, "Content-Type": "application/json" },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch { /* ignore */ }
    throw new Error(`${r.status}: ${msg}`);
  }
  return r.json();
}

export async function blobUrl(path: string): Promise<string> {
  const r = await fetch(path, { headers: { "X-Demo-User": user } });
  if (!r.ok) throw new Error(String(r.status));
  return URL.createObjectURL(await r.blob());
}

/** SSE over fetch so we can send the X-Demo-User header. Reconnects with Last-Event-ID. */
export function streamEvents(caseId: string, onEvent: (e: Evt) => void): () => void {
  const ctrl = new AbortController();
  let last = 0;
  (async () => {
    while (!ctrl.signal.aborted) {
      try {
        const r = await fetch(`/api/cases/${caseId}/events`, {
          headers: { "X-Demo-User": user, "Last-Event-ID": String(last) }, signal: ctrl.signal });
        if (!r.ok || !r.body) throw new Error("sse " + r.status);
        const rd = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
        for (;;) {
          const { value, done } = await rd.read();
          if (done) break;
          buf += dec.decode(value, { stream: true });
          let i;
          while ((i = buf.indexOf("\n\n")) >= 0) {
            const chunk = buf.slice(0, i); buf = buf.slice(i + 2);
            const line = chunk.split("\n").find((l) => l.startsWith("data: "));
            if (line) { const e: Evt = JSON.parse(line.slice(6)); last = Math.max(last, e.seq); onEvent(e); }
          }
        }
      } catch { /* retry */ }
      await new Promise((res) => setTimeout(res, 1000));
    }
  })();
  return () => ctrl.abort();
}
