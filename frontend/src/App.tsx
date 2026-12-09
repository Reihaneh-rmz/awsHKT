import { useEffect, useState } from "react";
import { api, getUser, setUser, CaseView as CV } from "./api";
import { I18nProvider, useI18n } from "./i18n";
import Globe from "./Globe";
import CaseView from "./CaseView";
import TestLab from "./TestLab";

type Route = { name: "home" } | { name: "cases" } | { name: "case"; id: string; autoRun?: boolean } | { name: "lab" };

function Shell() {
  const { t, lang, setLang } = useI18n();
  const [route, setRoute] = useState<Route>({ name: "home" });
  const [planner, setPlanner] = useState<"live" | "scripted">("live");
  const [user, setU] = useState("u1");
  const [cfg, setCfg] = useState<any>(null);
  useEffect(() => { api("/api/config").then(setCfg).catch(() => setCfg(null)); }, []);
  const switchUser = (u: string) => { setUser(u); setU(u); setRoute({ name: "home" }); };

  const NavBtn = ({ r, label, soon }: { r?: Route; label: string; soon?: boolean }) => (
    <button disabled={soon} onClick={() => r && setRoute(r)}
      className={`px-3 py-1.5 rounded-lg text-sm flex items-center gap-2 ${r && route.name === r.name ? "text-light bg-elevated" : "text-ink2"} ${soon ? "opacity-60 cursor-not-allowed" : "hover:text-light"}`}>
      {label}{soon && <span className="badge badge-soon">{t("comingSoon")}</span>}
    </button>
  );

  return (
    <div className="min-h-full flex flex-col">
      <header className="flex items-center gap-3 px-5 py-3 border-b border-gold/20 flex-wrap">
        <button onClick={() => setRoute({ name: "home" })} className="text-gold font-semibold tracking-wide text-lg">◉ {t("appName")}</button>
        <span className="badge">{t("synthetic")}</span>
        <nav className="flex gap-1 mx-4 flex-wrap">
          <NavBtn r={{ name: "home" }} label={t("home")} />
          <NavBtn r={{ name: "cases" }} label={t("myCases")} />
          <NavBtn soon label={t("explore")} />
          <NavBtn soon label={t("news")} />
          <NavBtn r={{ name: "lab" }} label={t("testLab")} />
        </nav>
        <div className="ms-auto flex items-center gap-3 text-xs text-ink2">
          <label className="flex items-center gap-1">{t("planner")}
            <select value={planner} onChange={(e) => setPlanner(e.target.value as any)} className="bg-surface border border-gold/30 rounded px-1 py-0.5 text-light">
              <option value="live">{t("live")}</option><option value="scripted">{t("scripted")}</option>
            </select>
          </label>
          <label className="flex items-center gap-1">{t("user")}
            <select value={user} onChange={(e) => switchUser(e.target.value)} className="bg-surface border border-gold/30 rounded px-1 py-0.5 text-light">
              <option value="u1">u1</option><option value="u2">u2</option>
            </select>
          </label>
          <div className="flex border border-gold/40 rounded-lg overflow-hidden">
            <button onClick={() => setLang("en")} className={`px-2 py-1 ${lang === "en" ? "bg-gold text-black" : ""}`}>EN</button>
            <button onClick={() => setLang("ar")} className={`px-2 py-1 ${lang === "ar" ? "bg-gold text-black" : ""}`}>العربية</button>
          </div>
        </div>
      </header>
      <main className="flex-1 min-h-0">
        {route.name === "home" && <Home planner={planner} onCreated={(id) => setRoute({ name: "case", id, autoRun: true })} />}
        {route.name === "cases" && <Cases onOpen={(id) => setRoute({ name: "case", id })} user={user} />}
        {route.name === "case" && <CaseView key={route.id + user} id={route.id} autoRun={route.autoRun} planner={planner} cfg={cfg} />}
        {route.name === "lab" && <TestLab />}
      </main>
      <footer className="text-[11px] text-ink2 px-5 py-2 border-t border-gold/10 flex gap-4 flex-wrap">
        <span>{t("syntheticFixture")} · mock submission only · no real government connection</span>
        {cfg && <span>AWS {cfg.region} · {cfg.model_id} · Textract {cfg.textract_enabled ? "on" : "off (fixture)"}</span>}
      </footer>
    </div>
  );
}

type Msg = { role: "user" | "ai"; text: string; meta?: string; openCase?: boolean };

function Home({ planner, onCreated }: { planner: string; onCreated: (id: string) => void }) {
  const { t } = useI18n();
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const go = async (g: string) => {
    if (!g.trim() || busy) return;
    setBusy(true); setErr(""); setGoal("");
    setMsgs((m) => [...m, { role: "user", text: g }]);
    try {
      const r: any = await api("/api/assist", { body: { question: g } });
      const meta = r.mode === "live" ? `AI · Bedrock ${r.model_id} · ${r.latency_ms} ms` : `AI unavailable (${r.error}) · keyword fallback, not AI`;
      setMsgs((m) => [...m, { role: "ai", text: r.answer || (r.open_case ? "Opening your Golden Visa (graduate) case…" : ""), meta, openCase: r.open_case }]);
      if (r.open_case) {
        const c: CV = await api("/api/cases", { body: { goal: g } });
        setTimeout(() => onCreated(c.id), 1800);
        return;
      }
    } catch (e: any) { setErr(e.message); }
    setBusy(false);
  };
  return (
    <div className="flex flex-col items-center justify-center pt-6 pb-10 gap-4">
      <Globe state={busy ? "THINKING" : "IDLE"} size={msgs.length ? 220 : 380} />
      <h1 className="text-2xl text-light -mt-4">{t("tagline")}</h1>
      {msgs.length > 0 && (
        <div className="w-[min(680px,92vw)] space-y-2">
          {msgs.map((m, i) => (
            <div key={i} className={`card p-3 text-sm ${m.role === "user" ? "ms-12 bg-elevated" : "me-12"}`}>
              <div dir="auto" className="whitespace-pre-wrap">{m.text.replace(/\*\*/g, "").replace(/^#+\s*/gm, "")}</div>
              {m.meta && <div className="text-[10px] text-ink2 mt-1 flex gap-2 flex-wrap"><span className="badge">{m.meta}</span>
                <span className="badge badge-soon">verify on u.ae / icp.gov.ae</span>{m.openCase && <span className="badge badge-ok">→ case opened</span>}</div>}
            </div>))}
          {busy && <div className="text-xs text-ink2 pulse inline-block px-2 rounded">…</div>}
        </div>)}
      <div className="card w-[min(680px,92vw)] flex items-center gap-2 p-2">
        <button className="btn" disabled title={t("comingSoon")}>＋</button>
        <input value={goal} onChange={(e) => setGoal(e.target.value)} onKeyDown={(e) => e.key === "Enter" && go(goal)}
          placeholder={t("prompt")} className="flex-1 bg-transparent outline-none px-2 py-2 text-ink placeholder:text-ink2" dir="auto" />
        <button className="btn" disabled title={t("comingSoon")}>🎙</button>
        <button className="btn btn-solid" disabled={busy || !goal.trim()} onClick={() => go(goal)}>{t("send")}</button>
      </div>
      {msgs.length === 0 && <button className="text-sm text-gold underline underline-offset-4" onClick={() => go(t("promptHint"))}>
        “{t("promptHint")}”
      </button>}
      <div className="flex gap-3 text-xs text-ink2">
        <span className="badge badge-soon">{t("explore")} · {t("comingSoon")}</span>
        <span className="badge badge-soon">{t("news")} · {t("comingSoon")}</span>
        <span className="badge">{t("planner")}: {planner}</span>
      </div>
      {err && <div className="text-err text-sm">{err}</div>}
    </div>
  );
}

function Cases({ onOpen, user }: { onOpen: (id: string) => void; user: string }) {
  const { t } = useI18n();
  const [list, setList] = useState<any[] | null>(null);
  useEffect(() => { api("/api/cases").then(setList); }, [user]);
  return (
    <div className="max-w-3xl mx-auto p-6 space-y-3">
      <h2 className="text-xl text-light">{t("myCases")} <span className="text-ink2 text-sm">({getUser()})</span></h2>
      {list?.length === 0 && <div className="text-ink2">{t("noCases")}</div>}
      {list?.map((c) => (
        <button key={c.id} onClick={() => onOpen(c.id)} className="card w-full text-start p-4 hover:shadow-[0_0_16px_rgba(212,175,103,.25)]">
          <div className="flex justify-between"><span className="text-light">{c.id} · {c.goal}</span>
            <span className="badge">{t("state." + c.state)}</span></div>
          <div className="text-xs text-ink2 mt-1">{t("readiness")}: {c.readiness.done}/{c.readiness.total}</div>
        </button>))}
    </div>
  );
}

export default function App() { return <I18nProvider><Shell /></I18nProvider>; }
