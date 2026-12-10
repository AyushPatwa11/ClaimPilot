import { FormEvent, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Bot,
  CalendarClock,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Download,
  ExternalLink,
  FileCheck2,
  FileText,
  Gauge,
  Globe,
  HelpCircle,
  Loader2,
  Lock,
  Mail,
  MessageCircle,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  Scale,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  Wrench,
} from "lucide-react";
import { api, pollAgentRun, uploadDocument, Workspace } from "../api";

type JourneyStage = "investigate" | "report" | "wizard" | "progress";
type ContactMethod = "email" | "whatsapp" | "website" | "manual";

const DOC_TYPE_OPTIONS = [
  ["invoice", "Invoice / Receipt"],
  ["warranty_policy", "Warranty / Return Policy"],
  ["service_report", "Service Center Report"],
  ["chat_log", "Support Chat / Email"],
  ["photo", "Defect Photo / Bill Image"],
  ["other", "Other Document"],
];

const SOLUTION_OPTIONS = [
  {
    key: "New same-model replacement",
    title: "Request a replacement",
    desc: "Ask the seller or manufacturer for a brand-new replacement of the same model.",
    why: "Best when the product has an early hardware/battery defect within warranty.",
    icon: RefreshCw,
  },
  {
    key: "Full refund",
    title: "Request a refund",
    desc: "Ask for your purchase amount to be refunded to your original payment method.",
    why: "Best when replacement is unavailable, out of stock, or the item failed repeatedly.",
    icon: RotateCcw,
  },
  {
    key: "Authorized repair",
    title: "Request a repair",
    desc: "Ask for a free authorized repair or part replacement under warranty.",
    why: "Best when the defect is minor or the warranty only covers repair first.",
    icon: Wrench,
  },
  {
    key: "Product exchange",
    title: "Request an exchange",
    desc: "Exchange the defective item for an equivalent model or store credit.",
    why: "Best when the original model is discontinued.",
    icon: Sparkles,
  },
  {
    key: "Formal investigation and explanation",
    title: "Ask for an explanation",
    desc: "Request a formal written investigation and clarification from the seller.",
    why: "Best when facts or rejection reasons are unclear.",
    icon: HelpCircle,
  },
];

export default function CasePage() {
  const { id = "" } = useParams();
  const [ws, setWs] = useState<Workspace | null>(null);
  const [stage, setStage] = useState<JourneyStage>("investigate");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [showDetails, setShowDetails] = useState(false);
  const stageHeadingRef = useRef<HTMLHeadingElement>(null);
  const pendingStageFocusRef = useRef<JourneyStage | null>(null);

  // Upload state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docType, setDocType] = useState("invoice");
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [uploadErr, setUploadErr] = useState("");

  // Missing info & contradictions
  const [answerDrafts, setAnswerDrafts] = useState<Record<string, string>>({});
  const [contradictionDrafts, setContradictionDrafts] = useState<Record<string, string>>({});

  // Guided Action Wizard state
  const [contactMethod, setContactMethod] = useState<ContactMethod | null>(null);
  const [wizardStep, setWizardStep] = useState(1);
  const [recipient, setRecipient] = useState("");
  const [subject, setSubject] = useState("");
  const [messageBody, setMessageBody] = useState("");
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);
  const [approvedChecked, setApprovedChecked] = useState(false);
  const [wizardResult, setWizardResult] = useState<Record<string, unknown> | null>(null);

  // Progress / Response / Follow-up state
  const [refNumber, setRefNumber] = useState("");
  const [subNotes, setSubNotes] = useState("");
  const [respSender, setRespSender] = useState("");
  const [respText, setRespText] = useState("");
  const [fupTitle, setFupTitle] = useState("Follow up if no seller response");
  const [fupDate, setFupDate] = useState("");

  const previousStageRef = useRef(stage);
  const previousWizardStepRef = useRef(wizardStep);
  useLayoutEffect(() => {
    const stageChanged = previousStageRef.current !== stage;
    const wizardStepChanged = previousWizardStepRef.current !== wizardStep;
    if (!stageChanged && stage === "wizard" && wizardStepChanged) {
      stageHeadingRef.current?.focus({ preventScroll: true });
    }
    previousStageRef.current = stage;
    previousWizardStepRef.current = wizardStep;
  }, [stage, wizardStep]);

  function focusStageHeadingAfterTransition(completedStage: JourneyStage) {
    if (pendingStageFocusRef.current !== completedStage) return;
    pendingStageFocusRef.current = null;
    stageHeadingRef.current?.focus({ preventScroll: true });
  }

  function setJourneyStage(nextStage: JourneyStage, shouldFocusHeading: boolean) {
    pendingStageFocusRef.current = shouldFocusHeading && nextStage !== stage ? nextStage : null;
    setStage(nextStage);
  }

  const load = useCallback(async (autoStage = false) => {
    try {
      const data = await api.workspace(id);
      setWs(data);
      setSelectedDocIds((current) =>
        current.filter((docId) => data.documents.some((document) => document.id === docId && document.scan_status === "clean"))
      );
      if (!respSender && data.case.seller) setRespSender(data.case.seller);
      if (autoStage) {
        if (data.submissions.length > 0 || data.responses.length > 0 || data.case.status === "RESOLVED" || data.case.status === "CLOSED") {
          setStage("progress");
        } else if (data.actions.length > 0 || data.agent_runs.length > 0) {
          setStage("report");
        } else {
          setStage("investigate");
        }
      }
      setError("");
    } catch (e) {
      setNotice("");
      setError((e as Error).message);
    }
  }, [id, respSender]);

  useEffect(() => {
    load(true);
  }, [load]);

  async function runAction(name: string, fn: () => Promise<unknown>, msg: string) {
    setBusy(name);
    setError("");
    setNotice("Updating your case…");
    try {
      await fn();
      await load();
      setNotice(msg);
    } catch (e) {
      setNotice("");
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function runInvestigationAndGenerate(shouldFocusHeading: boolean) {
    setBusy("investigate");
    setError("");
    setNotice("Running AI investigation...");
    try {
      const { run_id } = await api.investigate(id);
      const finished = await pollAgentRun(id, run_id);
      if (finished.status === "failed") {
        throw new Error(finished.error || "Investigation failed");
      }
      setNotice("Generating Resolution Report...");
      await api.generateResolution(id);
      await load();
      setJourneyStage("report", shouldFocusHeading);
      setNotice("Resolution Report ready.");
    } catch (e) {
      setNotice("");
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function handleUpload(e?: FormEvent) {
    if (e) e.preventDefault();
    if (!selectedFile) return;
    setUploadErr("");
    setUploadPct(0);
    setNotice(`Uploading ${selectedFile.name}.`);
    try {
      await uploadDocument(id, selectedFile, docType, setUploadPct);
      const name = selectedFile.name;
      setSelectedFile(null);
      setUploadPct(null);
      setNotice(`Uploaded ${name}.`);
      await load();
    } catch (err) {
      setUploadPct(null);
      setNotice("");
      setUploadErr((err as Error).message);
      await load();
    }
  }

  async function downloadDocument(docId: string, filename: string) {
    setError("");
    try {
      const blob = await api.downloadDocument(id, docId);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename.replace(/[\\/:*?"<>|]+/g, "_");
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  async function openResolutionPdf() {
    const popup = window.open("about:blank", "_blank");
    if (popup) popup.opener = null;
    setError("");
    try {
      const blob = await api.downloadPdf(id);
      const url = URL.createObjectURL(blob);
      if (popup) {
        popup.location.href = url;
      } else {
        const link = document.createElement("a");
        link.href = url;
        link.download = "claimpilot-resolution.pdf";
        document.body.appendChild(link);
        link.click();
        link.remove();
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (reason) {
      popup?.close();
      setError((reason as Error).message);
    }
  }

  function openWizard(method: ContactMethod, shouldFocusHeading = false) {
    if (!ws) return;
    const claimAct = ws.actions.find((a) => a.kind === "claim_request");
    setContactMethod(method);
    setWizardStep(1);
    setApprovedChecked(false);
    setWizardResult(null);
    setSubject(`Formal ${ws.case.desired_outcome || "Resolution"} Request — ${ws.case.product} (${ws.case.code})`);
    setMessageBody(
      claimAct?.content ||
        `Dear ${ws.case.seller || "Support Team"},\n\nI am writing regarding my ${ws.case.product} (${ws.case.code}). Issue: ${ws.case.description}\nRequested resolution: ${ws.case.desired_outcome || "Replacement / Refund"}.`
    );
    if (method === "email") setRecipient(claimAct?.recipient || `${(ws.case.seller || "support").toLowerCase().replace(/\s+/g, "")}@support.com`);
    else if (method === "whatsapp") setRecipient("");
    else if (method === "website") setRecipient("https://consumerhelpline.gov.in");
    else setRecipient(ws.case.seller || "Official Support");
    setJourneyStage("wizard", shouldFocusHeading);
  }

  async function handleApproveAndDispatch() {
    if (!ws || !contactMethod) return;
    setBusy("dispatch");
    setError("");
    setNotice("Preparing your approved complaint…");
    try {
      let claimAct = ws.actions.find((a) => a.kind === "claim_request");
      if (!claimAct) {
        await api.generateResolution(id);
        const fresh = await api.workspace(id);
        claimAct = fresh.actions.find((a) => a.kind === "claim_request");
      }
      if (!claimAct) throw new Error("Could not prepare complaint draft.");

      const reviewedSubject = contactMethod === "email" ? subject : "";
      await api.patchResolution(id, claimAct.id, messageBody, recipient, reviewedSubject);
      const appr = await api.requestApproval(
        id,
        claimAct.id,
        recipient,
        contactMethod,
        reviewedSubject,
        selectedDocIds
      );
      await api.decideApproval(id, appr.id, "approve", `Approved via ${contactMethod} wizard`);
      const execRes = await api.executeApproval(id, appr.id);
      setWizardResult(execRes);
      setWizardStep(6);
      await load();
      setNotice("Complaint approved and prepared.");
    } catch (e) {
      setNotice("");
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  if (error && !ws) {
    return (
      <div role="alert" className="p-10 text-center text-red-600">
        {error} <Link to="/dashboard" className="underline">Back</Link>
      </div>
    );
  }
  if (!ws) return <div role="status" className="muted p-10 text-center">Loading case details…</div>;

  const { case: c, next_best_action: nba, documents, evidence, policy_clauses, questions, contradictions, actions, submissions, responses, followup_jobs, events, readiness_detail } = ws;
  const openQuestions = questions.filter((q) => q.status === "open");
  const openContradictions = contradictions.filter((x) => x.status === "open");
  const claimSummary = actions.find((a) => a.kind === "case_summary")?.content;
  const policySummary = actions.find((a) => a.kind === "policy_summary")?.content;

  // Determine AI-recommended solution from case/plan
  const aiRecommendedKey = (() => {
    const strat = (c.plan?.strategy || c.desired_outcome || "").toLowerCase();
    if (strat.includes("refund")) return "Full refund";
    if (strat.includes("repair")) return "Authorized repair";
    if (strat.includes("exchange")) return "Product exchange";
    return "New same-model replacement";
  })();

  const stepsNav: { key: JourneyStage; label: string }[] = [
    { key: "investigate", label: "1. Documents & AI Investigation" },
    { key: "report", label: "2. Resolution Report & Solution" },
    { key: "wizard", label: "3. Contact Seller" },
    { key: "progress", label: "4. Complaint Progress" },
  ];

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 space-y-6">
      {/* Top Header + Journey Stepper */}
      <div className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="muted text-xs">{c.code} · {c.product} · {c.seller || "Seller"}</div>
            <h1 className="mt-1 text-2xl font-bold">{c.title}</h1>
          </div>
          <div className="flex items-center gap-2">
            <span className="rounded-full bg-brand/10 px-3 py-1 text-xs font-semibold text-blue-700 dark:text-blue-300">{c.status}</span>
            <button onClick={() => void openResolutionPdf()} className="btn-ghost px-3 py-1.5 text-xs">
              <Download size={14} /> PDF
            </button>
          </div>
        </div>

        <div className="mt-4 grid gap-2 sm:grid-cols-4">
          {stepsNav.map((s) => (
            <button
              key={s.key}
              onClick={(event) => {
                if (s.key === "wizard" && !contactMethod) openWizard("email", event.detail === 0);
                else setJourneyStage(s.key, event.detail === 0);
              }}
              aria-current={stage === s.key ? "step" : undefined}
              className={`rounded-xl px-3 py-2 text-left text-xs font-semibold transition ${
                stage === s.key
                  ? "bg-brand text-white"
                  : "border border-slate-500 bg-white text-navy hover:bg-slate-100 dark:border-slate-500 dark:bg-navy dark:text-slate-200"
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        {error && <div role="alert" className="mt-4 rounded-xl border border-red-300 bg-red-50 p-3 text-sm text-red-700 dark:border-red-400/30 dark:bg-red-400/10 dark:text-red-300">{error}</div>}
        {notice && <div role="status" className="mt-4 rounded-xl border border-teal/40 bg-teal/10 p-3 text-sm text-teal-800 dark:text-teal">{notice}</div>}
      </div>

      {/* STAGE 1: DOCUMENTS & AI INVESTIGATION */}
      <AnimatePresence mode="wait">
      {stage === "investigate" && (
        <motion.div
          key="investigate"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
          onAnimationComplete={() => focusStageHeadingAfterTransition("investigate")}
          className="space-y-6"
        >
          <form onSubmit={handleUpload} className="card space-y-3 p-6">
            <h2 ref={stageHeadingRef} tabIndex={-1} className="text-lg font-bold">Upload your supporting documents</h2>
            <p id="document-instructions" className="muted text-sm">Upload an invoice, warranty policy, service report, support chat, photo, or text file (PDF, PNG, JPG, WebP, or TXT).</p>
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="document-type" className="block text-sm font-medium">Document type</label>
                <select id="document-type" value={docType} onChange={(e) => setDocType(e.target.value)} aria-describedby="document-type-help" className="input mt-1">
                  {DOC_TYPE_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <p id="document-type-help" className="sr-only">Choose the category that best describes this file.</p>
              </div>
              <div className="sm:col-span-2">
                <label htmlFor="document-file" className="block text-sm font-medium">Supporting document</label>
                <input
                  id="document-file"
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.webp,.txt"
                  onChange={(e) => {
                    setSelectedFile(e.target.files?.[0] ?? null);
                    setUploadErr("");
                  }}
                  aria-invalid={uploadErr ? true : undefined}
                  aria-describedby={uploadErr ? "document-instructions upload-error" : "document-instructions"}
                  className="input mt-1"
                />
              </div>
            </div>
            {uploadPct !== null && (
              <div
                role="progressbar"
                aria-label="Document upload progress"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={uploadPct}
                aria-valuetext={`${uploadPct}% uploaded`}
                className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10"
              >
                <div className="h-full bg-teal transition-all" style={{ width: `${uploadPct}%` }} />
              </div>
            )}
            {uploadErr && <div id="upload-error" role="alert" className="text-xs text-red-600 dark:text-red-300">{uploadErr}</div>}
            <div className="flex flex-wrap gap-3">
              <button type="submit" disabled={!selectedFile || uploadPct !== null} className="btn-ghost">
                <Upload size={15} /> {uploadPct !== null ? `Uploading ${uploadPct}%…` : "Upload Document"}
              </button>
              <button
                type="button"
                onClick={(event) => void runInvestigationAndGenerate(event.detail === 0)}
                disabled={busy !== null || documents.length === 0}
                className="btn-primary"
              >
                {busy === "investigate" ? <Loader2 size={15} className="animate-spin" /> : <Bot size={15} />}
                {busy === "investigate" ? "Investigating & Building Report…" : "Run AI Investigation & Generate Report"}
              </button>
              <button
                type="button"
                onClick={(event) => setJourneyStage("report", event.detail === 0)}
                className="btn-ghost"
              >
                Continue to Resolution Report <ArrowRight size={15} />
              </button>
            </div>
          </form>

          {documents.length > 0 && (
            <div className="card p-5">
              <h3 className="font-semibold">Uploaded Documents ({documents.length})</h3>
              <ul className="mt-3 space-y-2 text-sm">
                {documents.map((d) => (
                  <li key={d.id} className="flex items-center justify-between rounded-xl border border-slate-200 p-3 dark:border-white/10">
                    <div>
                      <span className="font-medium">{d.filename}</span>{" "}
                      <span className="muted text-xs">({d.doc_type} · {(d.size_bytes / 1024).toFixed(1)} KB)</span>
                      <span className="muted ml-2 text-xs">Scan: {d.scan_status}</span>
                    </div>
                    <div className="flex items-center gap-3">
                      {d.status !== "processing_rejected" &&
                        ["pending", "unavailable", "failed"].includes(d.scan_status) && (
                        <button
                          onClick={() => runAction(`scan-${d.id}`, () => api.retryDocumentScan(id, d.id), `Scan approved ${d.filename}`)}
                          className="text-brand hover:underline text-xs dark:text-blue-300"
                        >
                          Retry scan
                        </button>
                      )}
                      <button
                        onClick={() => void downloadDocument(d.id, d.filename)}
                        disabled={d.scan_status !== "clean"}
                        aria-label={`Download ${d.filename}`}
                        className="text-brand hover:underline text-xs dark:text-blue-300 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Download size={14} />
                      </button>
                      <button onClick={() => runAction(`del-${d.id}`, () => api.deleteDocument(id, d.id), `Removed ${d.filename}`)} aria-label={`Delete ${d.filename}`} className="text-red-500 hover:underline text-xs">
                        <Trash2 size={14} />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </motion.div>
      )}

      {/* STAGE 2: RESOLUTION REPORT & SOLUTION SELECTION */}
      {stage === "report" && (
        <motion.div
          key="report"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
          onAnimationComplete={() => focusStageHeadingAfterTransition("report")}
          className="space-y-6"
        >
          {/* C. Prominent AI Resolution Recommendation Card */}
          <div className="card border-brand/40 bg-gradient-to-br from-brand/10 via-violet/5 to-transparent p-6">
            <div className="eyebrow flex items-center gap-1.5">
              <Sparkles size={14} /> AI Resolution Recommendation
            </div>
            <h2 ref={stageHeadingRef} tabIndex={-1} className="mt-2 text-xl font-bold">
              Based on your documents and the investigation, ClaimPilot recommends: {aiRecommendedKey}
            </h2>
            <p className="muted mt-2 text-sm">
              {c.plan?.strategy || claimSummary || `Your case involves ${c.product} purchased from ${c.seller || "the seller"} with a reported issue: ${c.description}`}
            </p>
            {policySummary && (
              <div className="mt-3 rounded-xl bg-white/70 p-3 text-xs dark:bg-navy/70">
                <strong>Policy context:</strong> {policySummary}
              </div>
            )}
            <p className="muted mt-3 text-xs">
              Note: This recommendation is advisory based on your uploaded evidence and is not a guarantee of outcome.
            </p>
          </div>

          {/* A & B. Complaint Summary & Key Findings */}
          <div className="grid gap-4 md:grid-cols-2">
            <div className="card p-5 space-y-2 text-sm">
              <h3 className="font-semibold">Complaint Summary</h3>
              <div><span className="muted">Product:</span> {c.product}</div>
              <div><span className="muted">Seller:</span> {c.seller || "—"}</div>
              <div><span className="muted">Purchase:</span> {c.purchase_date || "—"} {c.amount != null ? `· ₹${c.amount.toLocaleString("en-IN")}` : ""}</div>
              <div><span className="muted">Problem:</span> {c.description}</div>
              <div><span className="muted">Selected Remedy:</span> <strong>{c.desired_outcome || "Not selected"}</strong></div>
            </div>

            <div className="card p-5 space-y-2 text-sm">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold flex items-center gap-1.5"><Gauge size={15} className="text-brand dark:text-blue-300" /> Case Preparation Score</h3>
                <span className="text-xl font-bold">{c.readiness}/100</span>
              </div>
              <p className="muted text-xs">Measures documentation readiness, not probability of winning.</p>
              <div className="text-xs"><strong>Facts verified:</strong> {evidence.length} extracted · <strong>Policy clauses:</strong> {policy_clauses.length}</div>
              {openQuestions.length > 0 && (
                <div className="rounded-lg bg-amber-50 p-2.5 text-xs text-amber-900 dark:bg-amber-400/10 dark:text-amber-200">
                  <strong>{openQuestions.length} missing detail(s)</strong> — answering below strengthens your complaint.
                </div>
              )}
              {openContradictions.length > 0 && (
                <div className="rounded-lg bg-red-50 p-2.5 text-xs text-red-800 dark:bg-red-400/10 dark:text-red-200">
                  <strong>{openContradictions.length} contradiction(s)</strong> need your clarification.
                </div>
              )}
            </div>
          </div>

          {/* Inline Missing Questions / Contradictions if any */}
          {(openQuestions.length > 0 || openContradictions.length > 0) && (
            <div className="card p-5 space-y-4">
              <h3 className="font-semibold">Quick Clarifications Before Contacting Seller</h3>
              {openQuestions.map((q) => (
                <div key={q.id} className="space-y-1.5 text-sm">
                  <label htmlFor={`answer-${q.id}`} className="block font-medium">{q.question}</label>
                  <p id={`answer-help-${q.id}`} className="muted text-xs">{q.reason}</p>
                  <div className="flex gap-2">
                    <input
                      id={`answer-${q.id}`}
                      value={answerDrafts[q.id] ?? ""}
                      onChange={(e) => setAnswerDrafts({ ...answerDrafts, [q.id]: e.target.value })}
                      aria-describedby={`answer-help-${q.id}`}
                      placeholder="Your answer..."
                      className="input mt-0"
                    />
                    <button
                      onClick={() => runAction(`ans-${q.id}`, () => api.answerQuestion(id, q.id, answerDrafts[q.id] ?? ""), "Answer saved.")}
                      disabled={!(answerDrafts[q.id] ?? "").trim() || busy !== null}
                      className="btn-primary px-4 py-2 text-xs"
                    >
                      Save
                    </button>
                  </div>
                </div>
              ))}
              {openContradictions.map((con) => (
                <div key={con.id} className="rounded-xl border border-red-200 p-3 text-xs space-y-2">
                  <div className="font-semibold text-red-600 dark:text-red-300">Conflict: {con.topic}</div>
                  <div id={`conflict-context-${con.id}`}>{con.source_a}: <strong>{con.value_a}</strong> vs {con.source_b}: <strong>{con.value_b}</strong></div>
                  <label htmlFor={`contradiction-${con.id}`} className="block font-medium">Correct value for {con.topic}</label>
                  <div className="flex gap-2">
                    <input
                      id={`contradiction-${con.id}`}
                      value={contradictionDrafts[con.id] ?? con.value_a}
                      onChange={(e) => setContradictionDrafts({ ...contradictionDrafts, [con.id]: e.target.value })}
                      aria-describedby={`conflict-context-${con.id}`}
                      className="input mt-0"
                    />
                    <button
                      onClick={() => runAction(`res-${con.id}`, () => api.resolveContradiction(id, con.id, contradictionDrafts[con.id] ?? con.value_a, ""), "Conflict resolved.")}
                      className="btn-primary px-3 py-1.5 text-xs"
                    >
                      Confirm Value
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* 3. "What would you like to do?" — Selectable Resolution Cards */}
          <div className="card p-6 space-y-4">
            <div>
              <h2 className="text-lg font-bold">What would you like to do?</h2>
              <p className="muted text-sm">Choose your desired solution. ClaimPilot will preserve your choice and update your complaint draft.</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {SOLUTION_OPTIONS.map((opt) => {
                const Icon = opt.icon;
                const isSelected = c.desired_outcome.toLowerCase() === opt.key.toLowerCase();
                const isRec = opt.key === aiRecommendedKey;
                return (
                  <button
                    key={opt.key}
                    onClick={() => runAction(`sol-${opt.key}`, () => api.selectSolution(id, opt.key), `Selected "${opt.title}" and updated your complaint draft.`)}
                    aria-pressed={isSelected}
                    disabled={busy !== null}
                    className={`rounded-2xl border p-4 text-left transition ${
                      isSelected
                        ? "border-brand bg-brand/10 ring-2 ring-brand/30"
                        : "border-slate-500 hover:border-brand/50 dark:border-slate-500"
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <Icon size={18} className="text-brand dark:text-blue-300" />
                      {isRec && <span className="rounded-full bg-teal/15 px-2 py-0.5 text-[11px] font-semibold text-teal-700 dark:text-teal">Recommended</span>}
                    </div>
                    <div className="mt-2 font-semibold text-sm">{opt.title}</div>
                    <p className="muted mt-1 text-xs">{opt.desc}</p>
                  </button>
                );
              })}
            </div>
          </div>

          {/* 4. "How would you like to contact the seller?" */}
          <div className="card p-6 space-y-4">
            <div>
              <h2 className="text-lg font-bold">How would you like to contact the seller?</h2>
              <p className="muted text-sm">Select a channel to open the guided step-by-step action wizard.</p>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              {[
                { key: "email" as ContactMethod, icon: Mail, title: "Contact via Email", desc: "Prepare an email to the seller's verified support address; review it and send it yourself." },
                { key: "whatsapp" as ContactMethod, icon: MessageCircle, title: "Contact via WhatsApp", desc: "Prepare a concise complaint message and contact the seller through WhatsApp." },
                { key: "website" as ContactMethod, icon: Globe, title: "Submit through Official Website", desc: "Open the seller's or consumer portal's official complaint page with guided steps." },
                { key: "manual" as ContactMethod, icon: FileText, title: "Submit Manually", desc: "Download your complaint PDF package and follow step-by-step submission instructions." },
              ].map((ch) => {
                const Icon = ch.icon;
                return (
                  <button
                    key={ch.key}
                    onClick={(event) => openWizard(ch.key, event.detail === 0)}
                    className="flex items-start gap-3 rounded-2xl border border-slate-500 p-4 text-left transition hover:border-brand hover:bg-brand/5 dark:border-slate-500"
                  >
                    <div className="rounded-xl bg-brand/10 p-2.5 text-brand dark:text-blue-300"><Icon size={20} /></div>
                    <div>
                      <div className="font-semibold text-sm">{ch.title}</div>
                      <p className="muted mt-1 text-xs">{ch.desc}</p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </motion.div>
      )}

      {/* STAGE 3: GUIDED ACTION WIZARD */}
      {stage === "wizard" && contactMethod && (
        <motion.div
          key="wizard"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
          onAnimationComplete={() => focusStageHeadingAfterTransition("wizard")}
          className="card p-6 space-y-5"
        >
          <div className="flex items-center justify-between">
            <div>
              <div className="eyebrow">Guided Action Wizard · {contactMethod.toUpperCase()}</div>
              <h2 ref={stageHeadingRef} tabIndex={-1} className="mt-1 text-xl font-bold">Step {wizardStep} of 6</h2>
            </div>
            <button onClick={(event) => setJourneyStage("report", event.detail === 0)} className="btn-ghost px-3 py-1.5 text-xs">
              <ArrowLeft size={14} /> Back to Report
            </button>
          </div>

          {wizardStep === 1 && (
            <div className="space-y-3">
              <h3 className="font-semibold">Step 1 — Select Contact</h3>
              <p id="recipient-instructions" className="muted text-xs">
                {contactMethod === "email" && "Confirm the seller's official support email address."}
                {contactMethod === "whatsapp" && "Enter the seller's verified WhatsApp support number (with country code, e.g. 91XXXXXXXXXX)."}
                {contactMethod === "website" && "Confirm the official support or consumer portal URL."}
                {contactMethod === "manual" && "Confirm the seller or channel you will submit to."}
              </p>
              <label htmlFor="wizard-recipient" className="block text-sm font-medium">Recipient, official URL, or number</label>
              <input id="wizard-recipient" required value={recipient} onChange={(e) => setRecipient(e.target.value)} aria-describedby="recipient-instructions" className="input mt-0" />
              <button onClick={() => setWizardStep(2)} disabled={!recipient.trim()} className="btn-primary">Next: Prepare Complaint <ArrowRight size={15} /></button>
            </div>
          )}

          {wizardStep === 2 && (
            <div className="space-y-3">
              <h3 className="font-semibold">Step 2 — Prepare Complaint</h3>
              <p id="complaint-message-help" className="muted text-xs">Review and edit the complaint message before continuing.</p>
              {contactMethod === "email" && (
                <div>
                  <label htmlFor="wizard-subject" className="block text-sm font-medium">Email subject</label>
                  <input id="wizard-subject" value={subject} onChange={(e) => setSubject(e.target.value)} aria-describedby="complaint-message-help" className="input mt-1" />
                </div>
              )}
              <label htmlFor="wizard-message" className="block text-sm font-medium">Complaint message</label>
              <textarea id="wizard-message" rows={7} value={messageBody} onChange={(e) => setMessageBody(e.target.value)} aria-describedby="complaint-message-help" className="input mt-1" />
              <div className="flex gap-2">
                <button onClick={() => setWizardStep(1)} className="btn-ghost">Back</button>
                <button onClick={() => setWizardStep(3)} className="btn-primary">Next: Attach Documents <ArrowRight size={15} /></button>
              </div>
            </div>
          )}

          {wizardStep === 3 && (
            <div className="space-y-3">
              <h3 className="font-semibold">Step 3 — Attach Documents</h3>
              <div className="rounded-xl border border-brand/30 bg-brand/5 p-3 text-xs font-medium">
                ✓ Complaint Resolution PDF ({c.code}_resolution_package.pdf) is prepared separately and is not included in the selected evidence attachments.
              </div>
              {documents.filter((document) => document.scan_status === "clean").map((d) => (
                <label key={d.id} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={selectedDocIds.includes(d.id)}
                    onChange={(e) =>
                      setSelectedDocIds(e.target.checked ? [...selectedDocIds, d.id] : selectedDocIds.filter((x) => x !== d.id))
                    }
                  />
                  <span>{d.filename} <span className="muted text-xs">({d.doc_type})</span></span>
                </label>
              ))}
              {documents.some((document) => document.scan_status !== "clean") && (
                <p className="muted text-xs">Documents are selectable only after a successful malware scan.</p>
              )}
              <div className="flex gap-2">
                <button onClick={() => setWizardStep(2)} className="btn-ghost">Back</button>
                <button onClick={() => setWizardStep(4)} className="btn-primary">Next: Review <ArrowRight size={15} /></button>
              </div>
            </div>
          )}

          {wizardStep === 4 && (
            <div className="space-y-3">
              <h3 className="font-semibold">Step 4 — Review Exact Payload</h3>
              <div className="rounded-xl border border-slate-200 p-4 text-xs space-y-2 dark:border-white/10">
                <div><strong>Channel:</strong> {contactMethod}</div>
                <div><strong>Recipient:</strong> {recipient || "—"}</div>
                {contactMethod === "email" && <div><strong>Subject:</strong> {subject}</div>}
                <div><strong>Resolution PDF:</strong> prepared separately for manual submission</div>
                <div><strong>Evidence attachments:</strong> {selectedDocIds.length} selected document(s)</div>
                <pre className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 dark:bg-navy">{messageBody}</pre>
              </div>
              <div className="flex gap-2">
                <button onClick={() => setWizardStep(3)} className="btn-ghost">Back</button>
                <button onClick={() => setWizardStep(5)} className="btn-primary">Next: Approve & Prepare <ArrowRight size={15} /></button>
              </div>
            </div>
          )}

          {wizardStep === 5 && (
            <div className="space-y-4">
              <h3 className="font-semibold flex items-center gap-2"><Lock size={16} className="text-brand dark:text-blue-300" /> Step 5 — Explicit Human Approval</h3>
              <label className="flex items-start gap-2.5 rounded-xl border border-slate-500 p-4 text-sm dark:border-slate-500">
                <input type="checkbox" checked={approvedChecked} onChange={(e) => setApprovedChecked(e.target.checked)} className="mt-1" />
                <span>I have reviewed the exact recipient, message, and selected evidence files, and I approve ClaimPilot to prepare this complaint.</span>
              </label>
              <div className="flex gap-2">
                <button onClick={() => setWizardStep(4)} className="btn-ghost">Back</button>
                <button onClick={handleApproveAndDispatch} disabled={!approvedChecked || busy !== null} className="btn-primary">
                  {busy === "dispatch" ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
                  Approve & Continue
                </button>
              </div>
            </div>
          )}

          {wizardStep === 6 && (
            <div className="space-y-4">
              <h3 className="font-semibold flex items-center gap-2"><CheckCircle2 size={18} className="text-teal" /> Step 6 — Ready for Submission</h3>
              <p className="text-sm">{String(wizardResult?.message || "Approved and prepared.")}</p>

              <div className="flex flex-wrap gap-3">
                {contactMethod === "email" && (
                  <>
                    <a
                      href={`https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(recipient)}&su=${encodeURIComponent(subject)}&body=${encodeURIComponent(messageBody)}`}
                      target="_blank"
                      rel="noreferrer"
                      onClick={() => setNotice("Gmail compose opened in a new tab — attach your Complaint PDF and press Send.")}
                      className="btn-primary"
                    >
                      <Mail size={15} /> Open in Gmail
                    </a>
                    <a
                      href={`https://outlook.live.com/mail/0/deeplink/compose?to=${encodeURIComponent(recipient)}&subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(messageBody)}`}
                      target="_blank"
                      rel="noreferrer"
                      onClick={() => setNotice("Outlook Web compose opened in a new tab — attach your Complaint PDF and press Send.")}
                      className="btn-ghost"
                    >
                      <Mail size={15} /> Open in Outlook
                    </a>
                    <a
                      href={`mailto:${encodeURIComponent(recipient)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(messageBody)}`}
                      onClick={() => setNotice("Default email app opened — awaiting your submission.")}
                      className="btn-ghost"
                    >
                      <ExternalLink size={15} /> Default Email App
                    </a>
                  </>
                )}
                {contactMethod === "whatsapp" && (
                  <a
                    href={`https://wa.me/${recipient.replace(/\D/g, "")}?text=${encodeURIComponent(messageBody)}`}
                    target="_blank"
                    rel="noreferrer"
                    onClick={() => setNotice("WhatsApp opened — awaiting your send confirmation.")}
                    className="btn-primary"
                  >
                    <MessageCircle size={15} /> Open WhatsApp
                  </a>
                )}
                {contactMethod === "website" && (
                  <a href={recipient || "https://consumerhelpline.gov.in"} target="_blank" rel="noreferrer" className="btn-primary">
                    <Globe size={15} /> Open Official Portal
                  </a>
                )}
                <button onClick={() => void openResolutionPdf()} className="btn-ghost">
                  <Download size={15} /> Download Complaint PDF
                </button>
                <button
                  onClick={() => {
                    navigator.clipboard.writeText(messageBody);
                    setNotice("Complaint text copied.");
                  }}
                  className="btn-ghost"
                >
                  <Copy size={15} /> Copy Text
                </button>
              </div>

              <div className="border-t border-slate-200 pt-4 space-y-3 dark:border-white/10">
                <div className="font-semibold text-sm">Record your actual submission</div>
                <p id="submission-fields-help" className="muted text-xs">Record the reference number and any useful submission notes.</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <div>
                    <label htmlFor="submission-reference" className="block text-sm font-medium">Acknowledgement / reference number</label>
                    <input id="submission-reference" value={refNumber} onChange={(e) => setRefNumber(e.target.value)} aria-describedby="submission-fields-help" className="input mt-1" />
                  </div>
                  <div>
                    <label htmlFor="submission-notes" className="block text-sm font-medium">Notes (optional)</label>
                    <input id="submission-notes" value={subNotes} onChange={(e) => setSubNotes(e.target.value)} aria-describedby="submission-fields-help" className="input mt-1" />
                  </div>
                </div>
                <button
                  onClick={async (event) => {
                    const shouldFocusHeading = event.detail === 0;
                    await runAction(
                      "rec-sub",
                      () => api.recordSubmission(id, { channel: contactMethod, recipient, reference_number: refNumber, notes: subNotes }),
                      "Submission recorded."
                    );
                    setJourneyStage("progress", shouldFocusHeading);
                  }}
                  disabled={busy !== null}
                  className="btn-primary"
                >
                  I Have Submitted — Track Progress
                </button>
              </div>
            </div>
          )}
        </motion.div>
      )}

      {/* STAGE 4: COMPLAINT PROGRESS & RESPONSE ANALYSIS */}
      {stage === "progress" && (
        <motion.div
          key="progress"
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
          onAnimationComplete={() => focusStageHeadingAfterTransition("progress")}
          className="space-y-6"
        >
          {nba && (
            <div className="card border-brand/40 bg-brand/5 p-5">
              <div className="eyebrow">Next Recommended Action</div>
              <div className="mt-1 text-lg font-bold">{nba.title}</div>
              <p className="muted mt-1 text-sm">{nba.action} — {nba.reason}</p>
            </div>
          )}

          <div className="card p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 ref={stageHeadingRef} tabIndex={-1} className="font-semibold">Submission Status ({submissions.length})</h2>
              <div className="flex gap-2">
                <button onClick={() => runAction("res", () => api.resolveCase(id), "Case marked RESOLVED.")} className="btn-ghost px-3 py-1.5 text-xs">Mark Resolved</button>
                <button onClick={() => runAction("cls", () => api.closeCase(id), "Case CLOSED.")} className="btn-ghost px-3 py-1.5 text-xs">Close Case</button>
              </div>
            </div>
            {submissions.length === 0 ? (
              <p className="muted text-sm">No submission recorded yet.</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {submissions.map((s) => (
                  <li key={s.id} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
                    <strong>{s.channel}</strong> → {s.recipient || "Seller"} · Ref: <strong>{s.reference_number || "Pending"}</strong> · {new Date(s.submitted_at).toLocaleString()}
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="card p-5 space-y-3">
            <h2 className="font-semibold flex items-center gap-2"><MessageSquare size={16} className="text-brand dark:text-blue-300" /> Seller Response & AI Analysis</h2>
            <p id="response-help" className="muted text-xs">Waiting for seller response? Paste their reply below when it arrives.</p>
            <label htmlFor="response-sender" className="block text-sm font-medium">Sender</label>
            <input id="response-sender" value={respSender} onChange={(e) => setRespSender(e.target.value)} aria-describedby="response-help" className="input mt-0 text-xs" />
            <label htmlFor="response-message" className="block text-sm font-medium">Seller response</label>
            <textarea id="response-message" rows={3} value={respText} onChange={(e) => setRespText(e.target.value)} aria-describedby="response-help" className="input mt-0 text-xs" />
            <button
              onClick={() =>
                runAction("resp", async () => {
                  await api.recordResponse(id, { sender: respSender || c.seller || "Seller", channel: "email", raw_text: respText });
                  setRespText("");
                }, "Response analysed.")
              }
              disabled={!respText.trim() || busy !== null}
              className="btn-primary px-4 py-2 text-xs"
            >
              Analyse Seller Response
            </button>
            {responses.map((r) => (
              <div key={r.id} className="rounded-xl border border-slate-200 p-4 text-xs space-y-2 dark:border-white/10">
                <div className="flex justify-between font-semibold">
                  <span>What the seller said ({r.sender}):</span>
                  <span className="uppercase text-brand dark:text-blue-300">{r.outcome_detected}</span>
                </div>
                <p className="muted">{r.raw_text}</p>
                {r.analysis_json?.summary && (
                  <div className="rounded-lg bg-brand/5 p-2.5">
                    <div><strong>What it means:</strong> {r.analysis_json.summary}</div>
                    {r.analysis_json.recommended_next_step && (
                      <div className="mt-1"><strong>What ClaimPilot recommends:</strong> {r.analysis_json.recommended_next_step}</div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="card p-5 space-y-3">
            <h2 className="font-semibold flex items-center gap-2"><CalendarClock size={16} className="text-violet" /> Follow-up Reminder</h2>
            <p id="follow-up-help" className="muted text-xs">Would you like ClaimPilot to remind you to follow up if there is no response?</p>
            <div className="grid gap-2 sm:grid-cols-2 text-xs">
              <div>
                <label htmlFor="follow-up-title" className="block text-sm font-medium">Reminder title</label>
                <input id="follow-up-title" value={fupTitle} onChange={(e) => setFupTitle(e.target.value)} aria-describedby="follow-up-help" className="input mt-1" />
              </div>
              <div>
                <label htmlFor="follow-up-date" className="block text-sm font-medium">Reminder date and time</label>
                <input id="follow-up-date" type="datetime-local" value={fupDate} onChange={(e) => setFupDate(e.target.value)} aria-describedby="follow-up-help" className="input mt-1" />
              </div>
            </div>
            <button
              onClick={() =>
                runAction("fup", () => api.createFollowup(id, {
                  title: fupTitle,
                  scheduled_for: fupDate ? new Date(fupDate).toISOString() : new Date(Date.now() + 3 * 86400000).toISOString(),
                  timezone: "Asia/Kolkata",
                  deadline_kind: "user_configured_reminder",
                }), "Follow-up reminder scheduled.")
              }
              className="btn-ghost px-4 py-2 text-xs"
            >
              Schedule Reminder
            </button>
            {followup_jobs.map((j) => (
              <div key={j.id} className="text-xs muted">
                • {j.title} — {new Date(j.scheduled_for).toLocaleString()} ({j.status})
              </div>
            ))}
          </div>
        </motion.div>
      )}
      </AnimatePresence>

      {/* Collapsible Secondary Technical Details (Evidence, Policy, Audit Log) */}
      <div className="card p-4">
        <button
          onClick={() => setShowDetails((isOpen) => !isOpen)}
          aria-expanded={showDetails}
          aria-controls="case-technical-details"
          className="flex w-full items-center justify-between text-sm font-semibold"
        >
          <span>Technical Details, Evidence Citations & Audit Log ({evidence.length} facts · {policy_clauses.length} clauses · {events.length} events)</span>
          {showDetails ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>
        <div id="case-technical-details" hidden={!showDetails} className="mt-4 space-y-4 text-xs">
          <div>
            <div className="font-semibold mb-1">Extracted Facts</div>
            {evidence.map((e) => (
              <div key={e.id} className="muted">• <strong>{e.field_name}:</strong> {e.value} ({e.source_filename} p.{e.page ?? "?"})</div>
            ))}
          </div>
          <div>
            <div className="font-semibold mb-1">Policy Clauses</div>
            {policy_clauses.map((p) => (
              <div key={p.id} className="muted">• <strong>{p.clause_ref || p.kind}</strong> ({p.supports_claim}): {p.text}</div>
            ))}
          </div>
          <div>
            <div className="font-semibold mb-1">Audit Timeline</div>
            {events.map((ev) => (
              <div key={ev.id} className="muted">• {ev.message} ({new Date(ev.created_at).toLocaleString()})</div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
