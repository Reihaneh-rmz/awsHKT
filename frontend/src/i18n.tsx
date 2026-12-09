import { createContext, useContext, useEffect, useState, ReactNode } from "react";

export type Lang = "en" | "ar";
const D: Record<string, { en: string; ar: string }> = {
  appName: { en: "GovEase", ar: "جوف إيز" },
  tagline: { en: "Your UAE government-services copilot", ar: "مساعدك الذكي للخدمات الحكومية في الإمارات" },
  prompt: { en: "Tell me your goal…", ar: "أخبرني بهدفك…" },
  promptHint: { en: "I graduated and want a Golden Visa", ar: "تخرجت وأريد الإقامة الذهبية" },
  send: { en: "Send", ar: "إرسال" },
  home: { en: "Home", ar: "الرئيسية" }, myCases: { en: "My Cases", ar: "قضاياي" },
  explore: { en: "Explore Services", ar: "استكشاف الخدمات" }, news: { en: "News", ar: "الأخبار" },
  testLab: { en: "Test Lab", ar: "مختبر الاختبار" }, comingSoon: { en: "Coming soon", ar: "قريباً" },
  synthetic: { en: "Synthetic", ar: "بيانات تجريبية" }, syntheticFixture: { en: "Synthetic fixture", ar: "بيانات تجريبية" },
  roadmap: { en: "Roadmap", ar: "خارطة الطريق" }, readiness: { en: "Readiness", ar: "الجاهزية" },
  documents: { en: "Documents", ar: "المستندات" }, activity: { en: "Live agent activity", ar: "نشاط الوكيل المباشر" },
  evidence: { en: "Evidence & requirements", ar: "الأدلة والمتطلبات" },
  privacy: { en: "Privacy panel", ar: "لوحة الخصوصية" },
  upload: { en: "Upload GPA letter (synthetic sample)", ar: "رفع خطاب المعدل (نموذج تجريبي)" },
  runAgent: { en: "Run agent", ar: "تشغيل الوكيل" }, prepare: { en: "Prepare submission", ar: "تجهيز الطلب" },
  reviewApproval: { en: "Review approval", ar: "مراجعة الموافقة" },
  planner: { en: "Planner", ar: "المخطط" }, live: { en: "Live (Bedrock)", ar: "مباشر (Bedrock)" },
  scripted: { en: "Scripted (deterministic)", ar: "نصي (حتمي)" },
  deadline: { en: "days left", ar: "أيام متبقية" }, simClock: { en: "SIMULATED CLOCK", ar: "ساعة محاكاة" },
  expiry: { en: "Visa expiry", ar: "انتهاء التأشيرة" },
  missing: { en: "Missing fields", ar: "حقول ناقصة" }, citation: { en: "Cited requirement", ar: "المتطلب المستشهد به" },
  resolution: { en: "Proposed resolution", ar: "الحل المقترح" }, draft: { en: "Draft (not sent)", ar: "مسودة (لم تُرسل)" },
  sendDisabled: { en: "Send disabled: no verified contact", ar: "الإرسال معطّل: لا توجد جهة اتصال موثقة" },
  approve: { en: "Approve", ar: "موافقة" }, reject: { en: "Reject", ar: "رفض" },
  approvalTitle: { en: "Approve this exact submission", ar: "وافق على هذا الطلب بالتحديد" },
  payloadHash: { en: "Payload hash (SHA-256)", ar: "بصمة الحمولة (SHA-256)" },
  approvalNote: { en: "Any change to this payload invalidates the approval. Simulated submission only.", ar: "أي تغيير في هذه الحمولة يلغي الموافقة. تقديم محاكى فقط." },
  govStatus: { en: "Government status", ar: "الحالة الحكومية" }, state: { en: "Case state", ar: "حالة القضية" },
  close: { en: "Close", ar: "إغلاق" }, run: { en: "Run", ar: "تشغيل" }, runAll: { en: "Run All (S1–S5)", ar: "تشغيل الكل (S1–S5)" },
  liveSmoke: { en: "Live smoke (S0)", ar: "اختبار مباشر (S0)" },
  modelSaw: { en: "What the model saw", ar: "ما رآه النموذج" }, blocked: { en: "Blocked instructions", ar: "تعليمات محظورة" },
  sent: { en: "sent (masked)", ar: "أُرسل (مقنّع)" }, withheld: { en: "withheld", ar: "محجوب" },
  noCases: { en: "No cases yet", ar: "لا توجد قضايا بعد" },
  nationality: { en: "Nationality", ar: "الجنسية" }, user: { en: "User", ar: "المستخدم" },
  noDoc: { en: "Not yet scanned", ar: "لم يُفحص بعد" }, noImage: { en: "No image (fixture data only)", ar: "لا توجد صورة (بيانات تجريبية فقط)" },
  pending: { en: "pending", ar: "قيد الانتظار" },
  checklist: { en: "Requirements checklist", ar: "قائمة المتطلبات" }, needs: { en: "Needs", ar: "المطلوب" },
  missingLabel: { en: "Missing", ar: "ناقص" },
  "task.T1": { en: "Confirm passport", ar: "تأكيد جواز السفر" }, "task.T2": { en: "Confirm degree", ar: "تأكيد الشهادة" },
  "task.T3": { en: "Provide numeric GPA evidence", ar: "تقديم إثبات المعدل الرقمي" },
  "task.T4": { en: "Check name consistency", ar: "فحص تطابق الاسم" },
  "task.T5": { en: "Review and approve simulated submission", ar: "مراجعة واعتماد التقديم المحاكى" },
  "req.R1": { en: "Passport copy", ar: "نسخة جواز السفر" }, "req.R2": { en: "Degree certificate", ar: "شهادة التخرج" },
  "req.R3": { en: "Numeric GPA evidence", ar: "إثبات المعدل الرقمي" }, "req.R4": { en: "Name consistent across documents", ar: "اتساق الاسم بين المستندات" },
  "doc.degree": { en: "Degree certificate", ar: "شهادة التخرج" }, "doc.passport": { en: "Passport", ar: "جواز السفر" },
  "doc.gpa-letter": { en: "GPA letter", ar: "خطاب المعدل" }, "doc.passport-mismatch": { en: "Passport (mismatch)", ar: "جواز (غير متطابق)" },
  "doc.injection": { en: "Unclassified document", ar: "مستند غير مصنف" },
  "field.name": { en: "Name", ar: "الاسم" }, "field.degree": { en: "Degree", ar: "الدرجة" },
  "field.classification": { en: "Classification", ar: "التقدير" }, "field.gpa": { en: "GPA", ar: "المعدل" },
  "field.passport_number": { en: "Passport no.", ar: "رقم الجواز" }, "field.nationality": { en: "Nationality", ar: "الجنسية" },
  "state.CREATED": { en: "Created", ar: "تم الإنشاء" }, "state.ANALYZING": { en: "Analyzing", ar: "جارٍ التحليل" },
  "state.ACTION_REQUIRED": { en: "Action required", ar: "مطلوب إجراء" }, "state.WAITING_FOR_USER": { en: "Waiting for you", ar: "بانتظارك" },
  "state.READY_FOR_REVIEW": { en: "Ready for review", ar: "جاهز للمراجعة" }, "state.WAITING_FOR_APPROVAL": { en: "Waiting for approval", ar: "بانتظار الموافقة" },
  "state.SUBMITTED_SIMULATED": { en: "Submitted (simulated)", ar: "مُقدَّم (محاكاة)" },
  "gov.NOT_SUBMITTED": { en: "Not submitted", ar: "لم يُقدَّم" }, "gov.SUBMITTED_SIMULATED": { en: "SUBMITTED_SIMULATED", ar: "تم التقديم (محاكاة)" },
  "status.done": { en: "done", ar: "مكتمل" }, "status.blocked": { en: "blocked", ar: "معطّل" },
  "status.ready": { en: "ready", ar: "جاهز" }, "status.pending": { en: "pending", ar: "قيد الانتظار" },
  "res.R3.not_supplied": { en: "Ask your university for an official letter stating your numerical GPA and scale, then upload it.", ar: "اطلب من جامعتك خطاباً رسمياً يوضح معدلك التراكمي الرقمي وسلّمه، ثم ارفعه." },
};
const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: (k: string) => string }>(null as any);
export const useI18n = () => useContext(Ctx);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>("en");
  useEffect(() => { document.documentElement.lang = lang; document.documentElement.dir = lang === "ar" ? "rtl" : "ltr"; }, [lang]);
  const t = (k: string) => D[k]?.[lang] ?? D[k]?.en ?? k;
  return <Ctx.Provider value={{ lang, setLang, t }}>{children}</Ctx.Provider>;
}
