import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  Bell,
  Bot,
  CalendarClock,
  Check,
  CheckCircle2,
  Compass,
  Copy,
  Download,
  ExternalLink,
  FileCheck2,
  FileText,
  Flag,
  Gauge,
  GitCompare,
  HelpCircle,
  Loader2,
  Lock,
  MessageSquare,
  Pause,
  Pencil,
  Play,
  RefreshCw,
  Scale,
  Send,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import { api, PackageVerification, pollAgentRun, uploadDocument, Workspace } from "../api";

type Tab = "documents" | "evidence" | "policy" | "agent" | "resolution" | "approvals" | "tracking";

const DOC_TYPE_OPTIONS = [
  ["invoice", "Invoice / Receipt"],
  ["warranty_policy", "Warranty / Return Policy"],
  ["service_report", "Service Center Report"],
  ["chat_log", "Support Chat / Email"],
  ["photo", "Defect Photo / Bill Image"],
  ["other", "Other Document"],
];

const CONSEQUENTIAL_KINDS = new Set(["claim_request", "followup_message", "escalation_draft"]);

export default function CasePage() {
  const { id = "" } = useParams();
  const [ws, setWs] = useState<Workspace | null>(null);
  const [tab, setTab] = useState<Tab>("documents");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busyAction, setBusyAction] = useState<string | null>(null);

  // Upload state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [docType, setDocType] = useState("invoice");
  const [uploadPct, setUploadPct] = useState<number | null>(null);
  const [uploadErr, setUploadErr] = useState("");

  // Inline editing states
  const [editingEvId, setEditingEvId] = useState<string | null>(null);
  const [evDraftVal, setEvDraftVal] = useState("");
  const [answerDrafts, setAnswerDrafts] = useState<Record<string, string>>({});
  const [contradictionDrafts, setContradictionDrafts] = useState<Record<string, { chosen: string; note: string }>>({});
  const [actionDrafts, setActionDrafts] = useState<Record<string, string>>({});
  const [approvalRecipients, setApprovalRecipients] = useState<Record<string, string>>({});
  const [verification, setVerification] = useState<PackageVerification | null>(null);
  const [guidedInfo, setGuidedInfo] = useState<Record<string, unknown> | null>(null);

  // Tracking & Followup forms
  const [subChannel, setSubChannel] = useState("Xiaomi Official Support / Email");
  const [subRecipient, setSubRecipient] = useState("");
  const [subRef, setSubRef] = useState("");
  const [subNotes, setSubNotes] = useState("");
  const [respSender, setRespSender] = useState("");
  const [respText, setRespText] = useState("");
  const [fupTitle, setFupTitle] = useState("Follow up on replacement request");
  const [fupDate, setFupDate] = useState("");
  const [fupKind, setFupKind] = useState("user_configured_reminder");

  const load = useCallback(async () => {
    try {
      const data = await api.workspace(id);
      setWs(data);
      const drafts: Record<string, string> = {};
      const recs: Record<string, string> = {};
      data.actions.forEach((a) => {
        drafts[a.id] = a.content;
        recs[a.id] = a.recipient || data.case.seller || "Official Support";
      });
      setActionDrafts(drafts);
      setApprovalRecipients((prev) => ({ ...recs, ...prev }));
      if (!subRecipient && data.case.seller) setSubRecipient(data.case.seller);
      if (!respSender && data.case.seller) setRespSender(data.case.seller);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id, respSender, subRecipient]);

  useEffect(() => {
    load();
  }, [load]);

  async function runAction(name: string, fn: () => Promise<unknown>, successMsg: string, nextTab?: Tab) {
    setBusyAction(name);
    setError("");
    setNotice("");
    try {
      await fn();
      await load();
      setNotice(successMsg);
      if (nextTab) setTab(nextTab);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyAction(null);
    }
  }

  async function runAsyncAgent(name: string, startFn: () => Promise<{ run_id: string }>, label: string) {
    setBusyAction(name);
    setError("");
    setNotice(`${label} queued...`);
    try {
      const { run_id } = await startFn();
      setNotice(`Agent run ${run_id.slice(0, 8)} running...`);
      const finished = await pollAgentRun(id, run_id);
      await load();
      setTab("agent");
      if (finished.status === "failed") {
        setError(finished.error || "Agent run failed");
      } else {
        setNotice(`${label} completed (${finished.tool_calls_count} tools, ${finished.tokens_used} tokens).`);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUpload(e?: FormEvent) {
    if (e) e.preventDefault();
    if (!selectedFile) return;
    setUploadErr("");
    setUploadPct(0);
    try {
      await uploadDocument(id, selectedFile, docType, setUploadPct);
      const name = selectedFile.name;
      setSelectedFile(null);
      setUploadPct(null);
      setNotice(`Uploaded ${name}. Click "Run Investigation" or "Reanalyse" to extract facts.`);
      await load();
    } catch (err) {
      setUploadPct(null);
      setUploadErr((err as Error).message);
    }
  }

  if (error && !ws) {
    return (
      <div className="p-10 text-center text-red-600">
        {error} <Link to="/dashboard" className="underline">Back</Link>
      </div>
    );
  }
  if (!ws) return <div className="muted p-10 text-center">Loading case workspace…</div>;

  const {
    case: c,
    next_best_action: nba,
    documents,
    evidence,
    policy_clauses,
    questions,
    contradictions,
    plan_versions,
    agent_runs,
    agent_tasks,
    readiness_detail,
    actions,
    approvals,
    submissions,
    responses,
    followup_jobs,
    notifications,
    events,
  } = ws;
  const openQuestions = questions.filter((q) => q.status === "open");
  const openContradictions = contradictions.filter((x) => x.status === "open");
  const pendingApprovals = approvals.filter((a) => a.status === "pending");

  const tabs: { key: Tab; label: string; count?: number }[] = [
    { key: "documents", label: "Documents", count: documents.length },
    { key: "evidence", label: "Evidence & Gaps", count: evidence.length + openQuestions.length },
    { key: "policy", label: "Policy & Conflicts", count: policy_clauses.length + openContradictions.length },
    { key: "agent", label: "Agent & Plan", count: plan_versions.length },
    { key: "resolution", label: "Resolution & PDF", count: actions.length },
    { key: "approvals", label: "Approvals", count: pendingApprovals.length },
    { key: "tracking", label: "Tracking & Follow-up", count: submissions.length + responses.length },
  ];

  return (
    <div className="mx-auto max-w-6xl px-4 py-8">
      {/* Header + Action Toolbar */}
      <div className="card p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="muted text-xs">
              {c.code} · {c.complaint_type.replace(/_/g, " ")} · Plan v{c.plan_version ?? 0}
            </div>
            <h1 className="mt-1 text-2xl font-bold">{c.title}</h1>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded-full bg-slate-100 px-2.5 py-1 font-semibold dark:bg-white/10">{c.status}</span>
              {c.paused && <span className="rounded-full bg-amber-100 px-2.5 py-1 font-medium text-amber-800">Paused</span>}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => runAsyncAgent("investigate", () => api.investigate(id), "Investigation")}
              disabled={busyAction !== null || documents.length === 0}
              title={documents.length === 0 ? "Upload at least one document first" : "Run autonomous investigation"}
              className="btn-primary"
            >
              {busyAction === "investigate" ? <Loader2 size={15} className="animate-spin" /> : <Bot size={15} />}
              Run Investigation
            </button>

            {c.paused ? (
              <button
                onClick={() => runAsyncAgent("resume", () => api.resume(id), "Resumed investigation")}
                disabled={busyAction !== null}
                className="btn-ghost"
              >
                <Play size={15} /> Resume
              </button>
            ) : (
              <button
                onClick={() => runAction("pause", () => api.pause(id), "Investigation paused.")}
                disabled={busyAction !== null}
                className="btn-ghost"
              >
                <Pause size={15} /> Pause
              </button>
            )}

            <button
              onClick={() => runAsyncAgent("reanalyse", () => api.reanalyse(id), "Reanalysis")}
              disabled={busyAction !== null || documents.length === 0}
              className="btn-ghost"
            >
              {busyAction === "reanalyse" ? <Loader2 size={15} className="animate-spin" /> : <RefreshCw size={15} />}
              Reanalyse
            </button>

            <button
              onClick={() => runAction("gen", () => api.generateResolution(id), "Resolution package generated.", "resolution")}
              disabled={busyAction !== null}
              className="btn-ghost"
            >
              {busyAction === "gen" ? <Loader2 size={15} className="animate-spin" /> : <FileCheck2 size={15} />}
              Generate Resolution
            </button>

            <button
              onClick={async () => {
                setBusyAction("verify");
                setError("");
                try {
                  const res = await api.verifyResolution(id);
                  setVerification(res);
                  setTab("resolution");
                  setNotice(res.verified ? "Package verified for PDF export." : "Package has blockers before export.");
                } catch (e) {
                  setError((e as Error).message);
                } finally {
                  setBusyAction(null);
                }
              }}
              disabled={busyAction !== null}
              className="btn-ghost"
            >
              <ShieldCheck size={15} /> Verify Package
            </button>

            <a href={api.pdfUrl(id)} target="_blank" rel="noreferrer" className="btn-ghost">
              <Download size={15} /> Export PDF
            </a>
          </div>
        </div>

        {/* Next Best Action Deterministic Banner */}
        {nba && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-brand/30 bg-brand/5 p-3.5 text-sm">
            <div className="flex items-start gap-2.5">
              <Compass size={18} className="mt-0.5 text-brand" />
              <div>
                <div className="font-semibold">
                  Next Best Action: {nba.title}{" "}
                  <span className="muted text-xs font-normal">({nba.rule} · {nba.priority} priority)</span>
                </div>
                <div className="text-xs mt-0.5">{nba.action} — <span className="muted">{nba.reason}</span></div>
              </div>
            </div>
          </div>
        )}

        {error && (
          <div className="mt-4 rounded-xl border border-red-300 bg-red-50 p-3 text-sm text-red-700 dark:border-red-400/30 dark:bg-red-400/10 dark:text-red-300">
            {error}
          </div>
        )}
        {notice && (
          <div className="mt-4 rounded-xl border border-teal/40 bg-teal/10 p-3 text-sm text-teal-800 dark:text-teal">
            {notice}
          </div>
        )}
      </div>

      {/* Main Grid */}
      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <aside className="space-y-6">
          <div className="card p-5">
            <h2 className="font-semibold">Case Details</h2>
            <dl className="mt-3 space-y-2.5 text-sm">
              {([
                ["Product", c.product],
                ["Seller", c.seller || "—"],
                ["Purchase date", c.purchase_date ?? "—"],
                ["Amount", c.amount != null ? `₹${c.amount.toLocaleString("en-IN")}` : "—"],
                ["Problem", c.description],
                ["Desired outcome", c.desired_outcome || "—"],
              ] as const).map(([k, v]) => (
                <div key={k}>
                  <dt className="muted text-xs">{k}</dt>
                  <dd className="mt-0.5">{v}</dd>
                </div>
              ))}
            </dl>
          </div>

          {/* Case Preparation Score Card */}
          <div className="card p-5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-semibold">
                <Gauge size={16} className="text-brand" /> Case Preparation Score
              </div>
              <div className="text-2xl font-bold">
                {c.readiness}<span className="muted text-sm">/100</span>
              </div>
            </div>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
              <div className="h-full bg-brand transition-all" style={{ width: `${c.readiness}%` }} />
            </div>
            <p className="muted mt-2 text-xs">
              Measures documentation and verification readiness, not probability of winning.
            </p>

            {readiness_detail?.components && (
              <div className="mt-4 space-y-2 text-xs">
                {Object.entries(readiness_detail.components).map(([k, comp]) => (
                  <div key={k} className="flex items-center justify-between">
                    <span className="muted">
                      {k} ({Math.round(comp.weight * 100)}%) · {comp.label}
                    </span>
                    <span className="font-semibold">{comp.score}/100</span>
                  </div>
                ))}
              </div>
            )}

            {readiness_detail?.recommendations && readiness_detail.recommendations.length > 0 && (
              <div className="mt-4 border-t border-slate-200 pt-3 dark:border-white/10">
                <div className="text-xs font-semibold">Recommendations</div>
                <ul className="muted mt-1 list-disc space-y-1 pl-4 text-xs">
                  {readiness_detail.recommendations.map((r, i) => (
                    <li key={i}>{r}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {notifications.length > 0 && (
            <div className="card p-5">
              <div className="flex items-center gap-2 font-semibold text-sm">
                <Bell size={15} className="text-amber-500" /> Notifications ({notifications.length})
              </div>
              <ul className="mt-3 space-y-2 text-xs">
                {notifications.slice(0, 5).map((n) => (
                  <li key={n.id} className="rounded-lg border border-slate-200 p-2.5 dark:border-white/10">
                    <div className="font-semibold">{n.title}</div>
                    <div className="muted mt-0.5">{n.message}</div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="card p-5 text-sm">
            <div className="font-semibold">Official Escalation Channels</div>
            <div className="mt-3 flex flex-wrap gap-2">
              {[
                ["National Consumer Helpline", "https://consumerhelpline.gov.in"],
                ["e-Jagriti", "https://e-jagriti.gov.in"],
              ].map(([l, u]) => (
                <a key={l} href={u} target="_blank" rel="noreferrer" className="btn-ghost text-xs">
                  {l} <ExternalLink size={12} />
                </a>
              ))}
            </div>
          </div>
        </aside>

        {/* Right 2 Columns: Tabs */}
        <section className="space-y-4 lg:col-span-2">
          <div className="flex flex-wrap gap-2">
            {tabs.map((t) => (
              <button
                key={t.key}
                onClick={() => setTab(t.key)}
                className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                  tab === t.key
                    ? "bg-brand text-white"
                    : "border border-slate-200 bg-white text-navy hover:bg-slate-100 dark:border-white/10 dark:bg-surface dark:text-white dark:hover:bg-white/10"
                }`}
              >
                {t.label} {t.count !== undefined ? `(${t.count})` : ""}
              </button>
            ))}
          </div>

          {/* TAB 1: DOCUMENTS */}
          {tab === "documents" && (
            <div className="space-y-4">
              <form onSubmit={handleUpload} className="card space-y-3 p-5">
                <div className="font-semibold">Upload Supporting Document</div>
                <p className="muted text-xs">
                  PDF invoices, warranty policies, service reports, bill images (PNG/JPG/WEBP), or support chat logs (TXT). Max 10 MB.
                </p>
                <div className="grid gap-3 sm:grid-cols-3">
                  <select value={docType} onChange={(e) => setDocType(e.target.value)} className="input mt-0">
                    {DOC_TYPE_OPTIONS.map(([v, l]) => (
                      <option key={v} value={v}>{l}</option>
                    ))}
                  </select>
                  <input
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg,.webp,.txt"
                    onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                    className="input mt-0 sm:col-span-2"
                  />
                </div>
                {uploadPct !== null && (
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
                    <div className="h-full bg-teal transition-all" style={{ width: `${uploadPct}%` }} />
                  </div>
                )}
                {uploadErr && (
                  <div className="flex items-center justify-between rounded-lg bg-red-50 p-2.5 text-xs text-red-700 dark:bg-red-400/10 dark:text-red-300">
                    <span>{uploadErr}</span>
                    {selectedFile && (
                      <button type="button" onClick={() => handleUpload()} className="font-semibold underline">
                        Retry
                      </button>
                    )}
                  </div>
                )}
                <button type="submit" disabled={!selectedFile || uploadPct !== null} className="btn-primary">
                  <Upload size={15} /> {uploadPct !== null ? `Uploading ${uploadPct}%…` : "Upload Document"}
                </button>
              </form>

              <div className="card p-5">
                <h2 className="font-semibold">Uploaded Documents ({documents.length})</h2>
                {documents.length === 0 ? (
                  <p className="muted mt-2 text-sm">No documents uploaded yet. Upload an invoice and warranty policy to start.</p>
                ) : (
                  <ul className="mt-3 space-y-2">
                    {documents.map((d) => (
                      <li
                        key={d.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 font-medium">
                            <FileText size={15} className="text-brand" />
                            <span className="truncate">{d.filename}</span>
                            <span className="rounded bg-slate-100 px-2 py-0.5 text-xs dark:bg-white/10">{d.doc_type}</span>
                            <span className="rounded bg-blue-50 px-2 py-0.5 text-xs text-brand dark:bg-blue-500/20">{d.status}</span>
                          </div>
                          <div className="muted mt-1 text-xs">
                            {(d.size_bytes / 1024).toFixed(1)} KB
                            {d.page_count ? ` · ${d.page_count} page(s)` : ""}
                            {d.extraction_method ? ` · ${d.extraction_method}` : ""}
                            {d.quality != null ? ` · Quality ${Math.round(d.quality * 100)}%` : ""}
                            {d.sha256 ? ` · SHA256 ${d.sha256.slice(0, 10)}…` : ""}
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <a href={api.documentUrl(id, d.id)} target="_blank" rel="noreferrer" className="btn-ghost px-3 py-1.5 text-xs">
                            Open <ExternalLink size={12} />
                          </a>
                          <button
                            onClick={() => runAction(`del-${d.id}`, () => api.deleteDocument(id, d.id), `Removed ${d.filename}`)}
                            disabled={busyAction !== null}
                            className="btn-ghost px-3 py-1.5 text-xs text-red-600"
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}

          {/* TAB 2: EVIDENCE & MISSING INFO */}
          {tab === "evidence" && (
            <div className="space-y-4">
              <div className="card p-5">
                <div className="flex items-center gap-2 font-semibold">
                  <HelpCircle size={16} className="text-amber-500" /> Missing Information ({openQuestions.length} open)
                </div>
                {questions.length === 0 ? (
                  <p className="muted mt-2 text-sm">Run Investigation to detect missing information.</p>
                ) : (
                  <div className="mt-3 space-y-3">
                    {questions.map((q) => (
                      <div key={q.id} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10">
                        <div className="flex items-start justify-between gap-2">
                          <div className="font-medium">{q.question}</div>
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs capitalize dark:bg-white/10">
                            {q.status.replace(/_/g, " ")}
                          </span>
                        </div>
                        {q.reason && <p className="muted mt-1 text-xs">{q.reason}</p>}
                        {q.answer && (
                          <div className="mt-2 rounded-lg bg-teal/10 p-2 text-xs">
                            <strong>Saved answer:</strong> {q.answer}
                          </div>
                        )}
                        {q.status === "open" && (
                          <div className="mt-2 flex gap-2">
                            <input
                              type="text"
                              placeholder="Enter your answer..."
                              value={answerDrafts[q.id] ?? ""}
                              onChange={(e) => setAnswerDrafts({ ...answerDrafts, [q.id]: e.target.value })}
                              className="input mt-0"
                            />
                            <button
                              onClick={() =>
                                runAction(
                                  `ans-${q.id}`,
                                  () => api.answerQuestion(id, q.id, answerDrafts[q.id] ?? ""),
                                  "Answer saved to case."
                                )
                              }
                              disabled={!(answerDrafts[q.id] ?? "").trim() || busyAction !== null}
                              className="btn-primary whitespace-nowrap px-4 py-2 text-xs"
                            >
                              Save
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="card p-5">
                <h2 className="font-semibold">Extracted Evidence ({evidence.length})</h2>
                {evidence.length === 0 ? (
                  <p className="muted mt-2 text-sm">No facts extracted yet. Upload documents and click Run Investigation.</p>
                ) : (
                  <div className="mt-3 space-y-3">
                    {evidence.map((ev) => (
                      <div key={ev.id} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <span className="font-semibold">{ev.field_name}</span>: <span>{ev.value || ev.text}</span>
                          </div>
                          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs capitalize dark:bg-white/10">
                            {ev.verification} · {Math.round(ev.confidence * 100)}%
                          </span>
                        </div>
                        <div className="muted mt-1 text-xs">
                          Source: {ev.source_filename || ev.origin} {ev.page ? `(p.${ev.page})` : ""} · "{ev.text}"
                        </div>
                        {editingEvId === ev.id ? (
                          <div className="mt-2 flex gap-2">
                            <input value={evDraftVal} onChange={(e) => setEvDraftVal(e.target.value)} className="input mt-0" />
                            <button
                              onClick={() => {
                                setEditingEvId(null);
                                runAction(
                                  `ev-${ev.id}`,
                                  () => api.patchEvidence(id, ev.id, { verification: "corrected", value: evDraftVal }),
                                  "Fact corrected."
                                );
                              }}
                              className="btn-primary px-3 py-1.5 text-xs"
                            >
                              Save
                            </button>
                            <button onClick={() => setEditingEvId(null)} className="btn-ghost px-3 py-1.5 text-xs">
                              Cancel
                            </button>
                          </div>
                        ) : (
                          <div className="mt-2 flex flex-wrap gap-2">
                            <button
                              onClick={() =>
                                runAction(`conf-${ev.id}`, () => api.patchEvidence(id, ev.id, { verification: "confirmed" }), "Fact confirmed.")
                              }
                              className="btn-ghost px-2.5 py-1 text-xs"
                            >
                              <Check size={12} /> Confirm
                            </button>
                            <button
                              onClick={() => {
                                setEditingEvId(ev.id);
                                setEvDraftVal(ev.value ?? ev.text);
                              }}
                              className="btn-ghost px-2.5 py-1 text-xs"
                            >
                              <Pencil size={12} /> Correct
                            </button>
                            <button
                              onClick={() =>
                                runAction(`flag-${ev.id}`, () => api.patchEvidence(id, ev.id, { verification: "flagged" }), "Fact flagged.")
                              }
                              className="btn-ghost px-2.5 py-1 text-xs text-amber-600"
                            >
                              <Flag size={12} /> Flag
                            </button>
                            {ev.document_id && (
                              <a href={api.documentUrl(id, ev.document_id)} target="_blank" rel="noreferrer" className="btn-ghost px-2.5 py-1 text-xs">
                                Open Source <ExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 3: POLICY & CONTRADICTIONS */}
          {tab === "policy" && (
            <div className="space-y-4">
              <div className="card p-5">
                <div className="flex items-center gap-2 font-semibold">
                  <AlertTriangle size={16} className="text-red-500" /> Contradictions ({openContradictions.length} open)
                </div>
                {contradictions.length === 0 ? (
                  <p className="muted mt-2 text-sm">No contradictions detected across uploaded documents.</p>
                ) : (
                  <div className="mt-3 space-y-3">
                    {contradictions.map((con) => {
                      const draft = contradictionDrafts[con.id] ?? { chosen: con.value_a, note: "" };
                      return (
                        <div key={con.id} className="rounded-xl border border-red-200 bg-red-50/50 p-4 text-sm dark:border-red-400/20 dark:bg-red-400/5">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold">{con.topic}</span>
                            <span className="rounded-full bg-white px-2 py-0.5 text-xs capitalize dark:bg-white/10">{con.status}</span>
                          </div>
                          <p className="mt-1 text-xs">{con.description}</p>
                          <div className="mt-2 grid gap-2 sm:grid-cols-2">
                            <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs dark:border-white/10 dark:bg-navy">
                              <div className="muted font-semibold">{con.source_a}</div>
                              <div className="mt-1">{con.value_a}</div>
                            </div>
                            <div className="rounded-lg border border-slate-200 bg-white p-2.5 text-xs dark:border-white/10 dark:bg-navy">
                              <div className="muted font-semibold">{con.source_b}</div>
                              <div className="mt-1">{con.value_b}</div>
                            </div>
                          </div>
                          {con.status === "resolved" ? (
                            <div className="mt-2 text-xs text-teal-700 dark:text-teal">
                              <strong>Resolved:</strong> {con.chosen_value}
                            </div>
                          ) : (
                            <div className="mt-3 space-y-2">
                              <input
                                type="text"
                                value={draft.chosen}
                                onChange={(e) =>
                                  setContradictionDrafts({ ...contradictionDrafts, [con.id]: { ...draft, chosen: e.target.value } })
                                }
                                placeholder="Clarify which value is accurate..."
                                className="input mt-0"
                              />
                              <button
                                onClick={() =>
                                  runAction(
                                    `res-${con.id}`,
                                    () => api.resolveContradiction(id, con.id, draft.chosen, draft.note),
                                    "Contradiction resolved."
                                  )
                                }
                                className="btn-primary px-3 py-1.5 text-xs"
                              >
                                Resolve Contradiction
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              <div className="card p-5">
                <div className="flex items-center gap-2 font-semibold">
                  <Scale size={16} className="text-brand" /> Policy Clause Analysis ({policy_clauses.length})
                </div>
                {policy_clauses.length === 0 ? (
                  <p className="muted mt-2 text-sm">No policy clauses extracted yet. Upload a warranty/return policy PDF.</p>
                ) : (
                  <div className="mt-3 space-y-3">
                    {policy_clauses.map((cl) => (
                      <div key={cl.id} className="rounded-xl border border-slate-200 p-3 text-sm dark:border-white/10">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="font-semibold">
                            {cl.clause_ref || cl.kind} ·{" "}
                            <span className="muted font-normal text-xs">
                              {cl.source_filename} {cl.page ? `(p.${cl.page})` : ""}
                            </span>
                          </div>
                          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs capitalize dark:bg-white/10">
                            {cl.supports_claim}
                          </span>
                        </div>
                        <p className="mt-1.5 text-xs">{cl.text}</p>
                        {cl.relevance && <p className="mt-1.5 text-xs text-brand dark:text-teal"><strong>Relevance:</strong> {cl.relevance}</p>}
                        {cl.uncertainty && <p className="mt-1 text-xs text-amber-700 dark:text-amber-300"><strong>Uncertain:</strong> {cl.uncertainty}</p>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 4: AGENT COMMAND CENTRE & PLAN */}
          {tab === "agent" && (
            <div className="space-y-4">
              {agent_runs.length > 0 && (
                <div className="card p-5">
                  <h2 className="font-semibold">Agent Runs ({agent_runs.length})</h2>
                  <div className="mt-3 space-y-2 text-xs">
                    {agent_runs.map((r) => (
                      <div key={r.id} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
                        <div className="flex items-center justify-between font-semibold">
                          <span>Run {r.id.slice(0, 8)} · {r.trigger_event} ({r.mode})</span>
                          <span className="capitalize">{r.status} · {r.tool_calls_count} tools · {r.tokens_used} tokens</span>
                        </div>
                        {r.summary && <p className="muted mt-1 whitespace-pre-line">{r.summary}</p>}
                        {r.error && <p className="mt-1 text-red-600">{r.error}</p>}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="card p-5">
                <div className="flex items-center gap-2 font-semibold">
                  <GitCompare size={16} className="text-violet" /> Investigation Plan & Dynamic Replanning ({plan_versions.length})
                </div>
                {plan_versions.length === 0 ? (
                  <p className="muted mt-2 text-sm">No plan created yet. Run Investigation to generate Plan v1.</p>
                ) : (
                  <div className="mt-3 space-y-4">
                    {plan_versions.map((pv) => (
                      <div key={pv.id} className="rounded-xl border border-slate-200 p-4 text-sm dark:border-white/10">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-bold">Plan v{pv.version} ({pv.trigger_event})</span>
                          <span className="muted text-xs">{new Date(pv.created_at).toLocaleString()}</span>
                        </div>
                        <p className="mt-1 text-xs"><strong>Reason for change:</strong> {pv.reason_for_change}</p>
                        {pv.plan_data?.strategy && (
                          <p className="mt-1 text-xs"><strong>Strategy:</strong> {pv.plan_data.strategy} ({pv.plan_data.eligibility_status})</p>
                        )}
                        {pv.diff_summary?.length > 0 && (
                          <div className="mt-2 rounded-lg bg-violet/10 p-2.5 text-xs">
                            <div className="font-semibold">Changes from previous plan:</div>
                            <ul className="mt-1 list-disc pl-4">
                              {pv.diff_summary.map((d, i) => <li key={i}>{d}</li>)}
                            </ul>
                          </div>
                        )}
                        {pv.plan_data?.steps && (
                          <ul className="mt-2 space-y-1 text-xs">
                            {pv.plan_data.steps.map((s, i) => (
                              <li key={i} className="flex items-center gap-2">
                                <CheckCircle2 size={13} className={s.status === "done" || s.status === "completed" ? "text-teal" : "text-slate-400"} />
                                <span>{s.title}</span>
                                <span className="muted">({s.status})</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="card p-5">
                <h2 className="font-semibold">Agent Tool Executions ({agent_tasks.length})</h2>
                <ul className="mt-3 space-y-2 text-xs">
                  {agent_tasks.map((t) => (
                    <li key={t.id} className="rounded-lg border border-slate-200 p-2.5 dark:border-white/10">
                      <div className="flex items-center justify-between font-semibold">
                        <span>{t.tool} <span className="muted font-normal">[{t.permission_tier ?? "READ_ONLY"}]</span></span>
                        <span className={t.status === "completed" ? "text-teal" : "text-amber-600"}>{t.status}</span>
                      </div>
                      <div className="muted mt-0.5">{t.rationale}</div>
                      {t.error && <div className="mt-1 text-red-600">{t.error}</div>}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="card p-5">
                <h2 className="font-semibold">Case History / Audit Log ({events.length})</h2>
                <ol className="mt-3 space-y-2">
                  {events.map((ev) => (
                    <li key={ev.id} className="border-l-2 border-brand pl-3 text-xs">
                      <div>{ev.message}</div>
                      <div className="muted">{new Date(ev.created_at).toLocaleString()}</div>
                    </li>
                  ))}
                </ol>
              </div>
            </div>
          )}

          {/* TAB 5: RESOLUTION & PDF */}
          {tab === "resolution" && (
            <div className="space-y-4">
              {verification && (
                <div className={`card p-4 text-sm ${verification.can_export ? "border-teal/50" : "border-amber-400"}`}>
                  <div className="font-semibold">
                    Package Verification: {verification.verified ? "Ready for Export" : "Blockers Found"}
                  </div>
                  <ul className="mt-2 space-y-1 text-xs">
                    {verification.checks.map((ch) => (
                      <li key={ch.name}>{ch.passed ? "✓" : "✗"} <strong>{ch.name}</strong> — {ch.detail}</li>
                    ))}
                  </ul>
                  {verification.warnings.length > 0 && (
                    <div className="mt-2 text-xs text-amber-700 dark:text-amber-300">Warnings: {verification.warnings.join(" ")}</div>
                  )}
                </div>
              )}

              {actions.length === 0 ? (
                <div className="card p-6 text-center text-sm">
                  <p className="muted">No resolution package generated yet. Click "Generate Resolution" above.</p>
                </div>
              ) : (
                actions.map((act) => (
                  <div key={act.id} className="card space-y-2 p-5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="font-semibold">{act.title}</h3>
                      <span className="muted text-xs capitalize">{act.approval_status} · {act.execution_status}</span>
                    </div>
                    <textarea
                      rows={5}
                      value={actionDrafts[act.id] ?? act.content}
                      onChange={(e) => setActionDrafts({ ...actionDrafts, [act.id]: e.target.value })}
                      className="input"
                    />
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        onClick={() =>
                          runAction(
                            `save-${act.id}`,
                            () => api.patchResolution(id, act.id, actionDrafts[act.id] ?? act.content),
                            `Saved "${act.title}".`
                          )
                        }
                        className="btn-primary px-3 py-1.5 text-xs"
                      >
                        Save Edits
                      </button>
                      <button
                        onClick={() => {
                          navigator.clipboard.writeText(actionDrafts[act.id] ?? act.content);
                          setNotice(`Copied "${act.title}" to clipboard.`);
                        }}
                        className="btn-ghost px-3 py-1.5 text-xs"
                      >
                        <Copy size={12} /> Copy
                      </button>
                      {CONSEQUENTIAL_KINDS.has(act.kind) && (
                        <>
                          <input
                            type="text"
                            value={approvalRecipients[act.id] ?? ""}
                            onChange={(e) => setApprovalRecipients({ ...approvalRecipients, [act.id]: e.target.value })}
                            placeholder="Recipient email / portal"
                            className="input mt-0 w-48 py-1.5 text-xs"
                          />
                          <button
                            onClick={() =>
                              runAction(
                                `req-appr-${act.id}`,
                                () => api.requestApproval(id, act.id, approvalRecipients[act.id] ?? c.seller, "guided_manual"),
                                `Approval requested for "${act.title}".`,
                                "approvals"
                              )
                            }
                            className="btn-ghost px-3 py-1.5 text-xs text-brand"
                          >
                            <Lock size={12} /> Request Approval
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* TAB 6: APPROVAL CENTRE */}
          {tab === "approvals" && (
            <div className="space-y-4">
              {guidedInfo && (
                <div className="card border-brand/40 bg-brand/5 p-5 text-sm">
                  <div className="font-semibold">Guided Manual Submission Instructions</div>
                  <p className="mt-1 text-xs">{String(guidedInfo.message || "")}</p>
                  <button
                    onClick={() => setTab("tracking")}
                    className="btn-primary mt-3 px-3 py-1.5 text-xs"
                  >
                    Go to Complaint Tracking to Record Reference Number
                  </button>
                </div>
              )}

              <div className="card p-5">
                <div className="flex items-center gap-2 font-semibold">
                  <Lock size={16} className="text-brand" /> Approval Centre ({approvals.length})
                </div>
                <p className="muted mt-1 text-xs">
                  Level 2 Security: Every consequential action requires explicit human approval of the exact canonical payload hash, recipient, and attachment versions. Editing content invalidates prior approvals.
                </p>
                {approvals.length === 0 ? (
                  <p className="muted mt-4 text-sm">No approval requests yet. Open Resolution & PDF and click "Request Approval".</p>
                ) : (
                  <div className="mt-4 space-y-3">
                    {approvals.map((ap) => {
                      const act = actions.find((a) => a.id === ap.action_id);
                      return (
                        <div key={ap.id} className="rounded-xl border border-slate-200 p-4 text-xs dark:border-white/10">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-sm font-semibold">{act?.title ?? ap.action_id}</span>
                            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-semibold uppercase dark:bg-white/10">
                              {ap.status}
                            </span>
                          </div>
                          <div className="muted mt-1 space-y-0.5">
                            <div>Recipient: <strong>{act?.recipient || "—"}</strong> · Channel: {act?.channel || "guided_manual"}</div>
                            <div>Payload Hash (SHA-256): <code>{ap.payload_hash.slice(0, 24)}…</code></div>
                            <div>Attachments: {ap.attachment_versions.length} version(s) · Expires: {new Date(ap.expires_at).toLocaleString()}</div>
                          </div>
                          {act?.content && (
                            <pre className="mt-2 max-h-32 overflow-auto rounded-lg bg-slate-50 p-2.5 text-xs whitespace-pre-wrap dark:bg-navy">
                              {act.content}
                            </pre>
                          )}
                          <div className="mt-3 flex flex-wrap gap-2">
                            {ap.status === "pending" && (
                              <>
                                <button
                                  onClick={() => runAction(`app-${ap.id}`, () => api.decideApproval(id, ap.id, "approve"), "Approval granted.")}
                                  className="btn-primary px-3 py-1.5 text-xs"
                                >
                                  <Check size={12} /> Approve Exact Payload
                                </button>
                                <button
                                  onClick={() => runAction(`rej-${ap.id}`, () => api.decideApproval(id, ap.id, "reject", "User rejected"), "Approval rejected.")}
                                  className="btn-ghost px-3 py-1.5 text-xs text-red-600"
                                >
                                  Reject
                                </button>
                              </>
                            )}
                            {ap.status === "approved" && (
                              <button
                                onClick={async () => {
                                  setBusyAction(`exec-${ap.id}`);
                                  setError("");
                                  try {
                                    const res = await api.executeApproval(id, ap.id);
                                    setGuidedInfo(res);
                                    await load();
                                    setNotice(res.message);
                                  } catch (e) {
                                    setError((e as Error).message);
                                  } finally {
                                    setBusyAction(null);
                                  }
                                }}
                                className="btn-primary px-3 py-1.5 text-xs"
                              >
                                <Send size={12} /> Execute Approved Action
                              </button>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* TAB 7: TRACKING, RESPONSE ANALYSIS & AUTOMATION */}
          {tab === "tracking" && (
            <div className="space-y-4">
              {/* Guided Manual Submission */}
              <div className="card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="font-semibold">Guided Manual Submission & Reference Tracking</div>
                  <div className="flex gap-2">
                    <button onClick={() => runAction("res-case", () => api.resolveCase(id), "Case marked RESOLVED.")} className="btn-ghost px-3 py-1 text-xs">
                      Mark Resolved
                    </button>
                    <button onClick={() => runAction("cls-case", () => api.closeCase(id), "Case CLOSED.")} className="btn-ghost px-3 py-1 text-xs">
                      Close Case
                    </button>
                  </div>
                </div>
                <div className="grid gap-2 sm:grid-cols-3 text-xs">
                  <input value={subChannel} onChange={(e) => setSubChannel(e.target.value)} placeholder="Channel (e.g. NCH / Email)" className="input mt-0" />
                  <input value={subRecipient} onChange={(e) => setSubRecipient(e.target.value)} placeholder="Recipient" className="input mt-0" />
                  <input value={subRef} onChange={(e) => setSubRef(e.target.value)} placeholder="Complaint Ref # (e.g. MI-TKT-123)" className="input mt-0" />
                </div>
                <input value={subNotes} onChange={(e) => setSubNotes(e.target.value)} placeholder="Submission notes (optional)" className="input mt-0 text-xs" />
                <button
                  onClick={() =>
                    runAction(
                      "rec-sub",
                      () => api.recordSubmission(id, { channel: subChannel, recipient: subRecipient, reference_number: subRef, notes: subNotes }),
                      "Submission recorded."
                    )
                  }
                  disabled={!subChannel.trim() || busyAction !== null}
                  className="btn-primary px-4 py-2 text-xs"
                >
                  Record Manual Submission
                </button>
                {submissions.length > 0 && (
                  <ul className="mt-2 space-y-1.5 text-xs">
                    {submissions.map((s) => (
                      <li key={s.id} className="rounded-lg border border-slate-200 p-2.5 dark:border-white/10">
                        <strong>{s.channel}</strong> → {s.recipient || "—"} · Ref: <strong>{s.reference_number || "Pending"}</strong> ({s.status})
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              {/* Response Analysis */}
              <div className="card p-5 space-y-3">
                <div className="flex items-center gap-2 font-semibold">
                  <MessageSquare size={16} className="text-brand" /> Company Response & Analysis
                </div>
                <input value={respSender} onChange={(e) => setRespSender(e.target.value)} placeholder="Sender (e.g. Xiaomi Support)" className="input mt-0 text-xs" />
                <textarea rows={3} value={respText} onChange={(e) => setRespText(e.target.value)} placeholder="Paste the company's reply here to analyze..." className="input mt-0 text-xs" />
                <button
                  onClick={() =>
                    runAction(
                      "rec-resp",
                      async () => {
                        await api.recordResponse(id, { sender: respSender || "Support", channel: "email", raw_text: respText });
                        setRespText("");
                      },
                      "Company response recorded & analysed."
                    )
                  }
                  disabled={!respText.trim() || busyAction !== null}
                  className="btn-primary px-4 py-2 text-xs"
                >
                  Record & Analyse Response
                </button>
                {responses.length > 0 && (
                  <div className="mt-2 space-y-2 text-xs">
                    {responses.map((r) => (
                      <div key={r.id} className="rounded-xl border border-slate-200 p-3 dark:border-white/10">
                        <div className="flex justify-between font-semibold">
                          <span>From: {r.sender}</span>
                          <span>Outcome: {r.outcome_detected} ({r.sentiment})</span>
                        </div>
                        <p className="muted mt-1">{r.raw_text}</p>
                        {r.analysis_json?.summary && (
                          <div className="mt-2 rounded bg-brand/5 p-2">
                            <strong>AI Analysis:</strong> {r.analysis_json.summary}
                            {r.analysis_json.recommended_next_step && (
                              <div className="mt-1"><strong>Next Step:</strong> {r.analysis_json.recommended_next_step}</div>
                            )}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Persistent Follow-up Automation */}
              <div className="card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 font-semibold">
                    <CalendarClock size={16} className="text-violet" /> Follow-up Automation ({followup_jobs.length})
                  </div>
                  <button
                    onClick={() => runAction("run-due", () => api.runDueFollowups(id), "Checked due follow-up jobs.")}
                    className="btn-ghost px-3 py-1 text-xs"
                  >
                    Process Due Jobs Now
                  </button>
                </div>
                <div className="grid gap-2 sm:grid-cols-3 text-xs">
                  <input value={fupTitle} onChange={(e) => setFupTitle(e.target.value)} placeholder="Reminder title" className="input mt-0" />
                  <input type="datetime-local" value={fupDate} onChange={(e) => setFupDate(e.target.value)} className="input mt-0" />
                  <select value={fupKind} onChange={(e) => setFupKind(e.target.value)} className="input mt-0">
                    <option value="user_configured_reminder">User-configured reminder</option>
                    <option value="company_deadline">Company deadline</option>
                    <option value="legal_deadline">Legal deadline</option>
                  </select>
                </div>
                <button
                  onClick={() =>
                    runAction(
                      "add-fup",
                      () =>
                        api.createFollowup(id, {
                          title: fupTitle,
                          scheduled_for: fupDate ? new Date(fupDate).toISOString() : new Date(Date.now() + 86400000).toISOString(),
                          timezone: "Asia/Kolkata",
                          deadline_kind: fupKind,
                        }),
                      "Persistent follow-up reminder scheduled."
                    )
                  }
                  disabled={!fupTitle.trim() || busyAction !== null}
                  className="btn-primary px-4 py-2 text-xs"
                >
                  Schedule Follow-up Reminder
                </button>
                {followup_jobs.length > 0 && (
                  <ul className="mt-2 space-y-2 text-xs">
                    {followup_jobs.map((j) => (
                      <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 p-2.5 dark:border-white/10">
                        <div>
                          <strong>{j.title}</strong> · {j.deadline_kind.replace(/_/g, " ")} · Due {new Date(j.scheduled_for).toLocaleString()} ({j.status})
                        </div>
                        <div className="flex gap-1.5">
                          {j.status === "scheduled" && (
                            <button onClick={() => runAction(`pf-${j.id}`, () => api.pauseFollowup(id, j.id), "Paused.")} className="btn-ghost px-2 py-1 text-xs">Pause</button>
                          )}
                          {j.status === "paused" && (
                            <button onClick={() => runAction(`rf-${j.id}`, () => api.resumeFollowup(id, j.id), "Resumed.")} className="btn-ghost px-2 py-1 text-xs">Resume</button>
                          )}
                          {j.status !== "cancelled" && (
                            <button onClick={() => runAction(`cf-${j.id}`, () => api.cancelFollowup(id, j.id), "Cancelled.")} className="btn-ghost px-2 py-1 text-xs text-red-600">Cancel</button>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
