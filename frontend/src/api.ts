const BASE = import.meta.env.VITE_API_URL ?? "";

export type AuthUser = {
  id: string;
  email: string;
  full_name: string;
};

export type AuthResponse = {
  access_token: string;
  token_type: "bearer";
  user: AuthUser;
};

export type RegistrationResponse = {
  detail: string;
};

let accessToken: string | null = null;

export function setAccessToken(token: string | null) {
  accessToken = token;
}

export type DocumentItem = {
  id: string;
  filename: string;
  mime_type: string;
  doc_type: string;
  size_bytes: number;
  sha256?: string;
  status: string;
  scan_status: "pending" | "clean" | "infected" | "unsupported" | "failed" | "unavailable";
  scan_started_at: string | null;
  scan_completed_at: string | null;
  extraction_method: string | null;
  page_count: number | null;
  quality: number | null;
  created_at: string;
};

export type Case = {
  id: string;
  code: string;
  title: string;
  complaint_type: string;
  product: string;
  seller: string;
  purchase_date: string | null;
  amount: number | null;
  description: string;
  desired_outcome: string;
  status: string;
  paused?: boolean;
  serial_number?: string | null;
  readiness: number;
  plan_version?: number;
  plan?: {
    version?: number;
    strategy?: string;
    eligibility_status?: string;
    reason_for_change?: string;
    steps?: { title: string; status: string }[];
  } | null;
  created_at: string;
  updated_at: string;
  documents?: DocumentItem[];
};

export type CaseInput = {
  complaint_type: string;
  product: string;
  seller: string;
  purchase_date: string | null;
  amount: number | null;
  description: string;
  desired_outcome: string;
};

export type EvidenceItem = {
  id: string;
  document_id: string | null;
  field_name: string;
  source_filename: string;
  category: string;
  value: string | null;
  text: string;
  origin: string;
  page: number | null;
  confidence: number;
  verification: "unverified" | "confirmed" | "corrected" | "flagged";
  user_note: string | null;
};

export type PolicyClauseItem = {
  id: string;
  document_id: string | null;
  source_filename: string;
  clause_ref: string;
  kind: string;
  text: string;
  page: number | null;
  relevance: string;
  uncertainty: string;
  supports_claim: string;
};

export type CaseQuestionItem = {
  id: string;
  question_key: string;
  question: string;
  reason: string;
  answer: string | null;
  status: string;
};

export type ContradictionItem = {
  id: string;
  topic: string;
  description: string;
  source_a: string;
  value_a: string;
  source_b: string;
  value_b: string;
  status: string;
  chosen_value: string | null;
  resolution_note: string | null;
};

export type PlanVersionItem = {
  id: string;
  version: number;
  trigger_event: string;
  reason_for_change: string;
  plan_data: {
    strategy?: string;
    eligibility_status?: string;
    steps?: { title: string; status: string }[];
  };
  diff_summary: string[];
  created_at: string;
};

export type AgentRunItem = {
  id: string;
  trigger_event: string;
  status: string;
  mode: string;
  tool_calls_count: number;
  tokens_used: number;
  tools_executed: string[];
  summary: string;
  error: string | null;
  created_at: string;
  finished_at: string | null;
};

export type AgentTaskItem = {
  id: string;
  run_id?: string | null;
  tool: string;
  permission_tier?: string;
  rationale: string;
  status: string;
  output_summary: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
};

export type ReadinessDetail = {
  overall: number;
  label?: string;
  components: Record<string, { label: string; weight: number; score: number }>;
  recommendations: string[];
  disclaimer: string;
};

export type NextBestAction = {
  rule: string;
  title: string;
  action: string;
  priority: string;
  reason: string;
};

export type ActionItem = {
  id: string;
  kind: string;
  title: string;
  subject?: string;
  content: string;
  permission_tier?: string;
  recipient?: string;
  channel?: string;
  payload_hash?: string | null;
  approval_status: string;
  execution_status?: string;
};

export type ApprovalItem = {
  id: string;
  action_id: string;
  payload_hash: string;
  attachment_versions: { id: string; sha256: string }[];
  status: string;
  expires_at: string;
  decided_at: string | null;
  decision_note: string | null;
  created_at: string;
};

export type ApprovalRequestResult = {
  id: string;
  action_id: string;
  payload_hash: string;
  status: string;
  expires_at: string;
};

export type ApprovedActionPayload = {
  action_id: string;
  case_id: string;
  kind: string;
  title: string;
  subject: string;
  body: string;
  recipient: string;
  channel: string;
  attachment_ids: string[];
  attachments: { id: string; sha256: string }[];
};

export type SubmissionItem = {
  id: string;
  channel: string;
  mode: string;
  recipient: string;
  reference_number: string;
  status: string;
  notes: string;
  submitted_at: string;
};

export type ResponseItem = {
  id: string;
  sender: string;
  channel: string;
  received_at: string;
  raw_text: string;
  sentiment: string;
  outcome_detected: string;
  analysis_json: {
    summary?: string;
    key_points?: string[];
    recommended_next_step?: string;
  } | null;
};

export type FollowupJobItem = {
  id: string;
  title: string;
  scheduled_for: string;
  timezone: string;
  deadline_kind: string;
  status: string;
  retry_count: number;
  last_error: string | null;
};

export type NotificationItem = {
  id: string;
  kind: string;
  title: string;
  message: string;
  read: boolean;
  created_at: string;
};

export type AgentEvent = {
  id: string;
  event_type: string;
  message: string;
  data: Record<string, unknown> | null;
  created_at: string;
};

export type PackageVerification = {
  verified: boolean;
  can_export: boolean;
  checks: { name: string; passed: boolean; detail: string }[];
  blockers: string[];
  warnings: string[];
};

export type Workspace = {
  case: Case;
  next_best_action: NextBestAction;
  documents: DocumentItem[];
  evidence: EvidenceItem[];
  policy_clauses: PolicyClauseItem[];
  questions: CaseQuestionItem[];
  contradictions: ContradictionItem[];
  plan_versions: PlanVersionItem[];
  agent_runs: AgentRunItem[];
  agent_tasks: AgentTaskItem[];
  readiness_detail: ReadinessDetail | null;
  actions: ActionItem[];
  approvals: ApprovalItem[];
  submissions: SubmissionItem[];
  responses: ResponseItem[];
  followup_jobs: FollowupJobItem[];
  notifications: NotificationItem[];
  events: AgentEvent[];
};

async function req<T>(path: string, init?: RequestInit, authenticated = true): Promise<T> {
  let res: Response;
  try {
    const headers = new Headers(init?.headers);
    if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (authenticated && accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
    res = await fetch(BASE + path, {
      ...init,
      headers,
    });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running on port 8000?");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const d = body?.detail;
    throw new Error(typeof d === "string" ? d : d ? "Please check the form fields." : `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

async function reqBlob(path: string): Promise<Blob> {
  let res: Response;
  try {
    const headers = new Headers();
    if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
    res = await fetch(BASE + path, { headers });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running on port 8000?");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${res.status})`);
  }
  return res.blob();
}

export function uploadDocument(
  caseId: string,
  file: File,
  docType: string,
  onProgress?: (pct: number) => void
): Promise<DocumentItem> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}/api/cases/${caseId}/documents`);
    if (accessToken) xhr.setRequestHeader("Authorization", `Bearer ${accessToken}`);
    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable && onProgress) {
        onProgress(Math.round((ev.loaded / ev.total) * 100));
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch {
          reject(new Error("Invalid server response"));
        }
      } else {
        try {
          const body = JSON.parse(xhr.responseText);
          reject(new Error(body?.detail || `Upload failed (${xhr.status})`));
        } catch {
          reject(new Error(`Upload failed (${xhr.status})`));
        }
      }
    };
    xhr.onerror = () => reject(new Error("Network error during file upload"));
    const fd = new FormData();
    fd.append("file", file);
    fd.append("doc_type", docType);
    xhr.send(fd);
  });
}

export async function pollAgentRun(caseId: string, runId: string): Promise<AgentRunItem> {
  for (let i = 0; i < 200; i++) {
    const run = await req<AgentRunItem>(`/api/cases/${caseId}/agent-runs/${runId}`);
    if (run.status !== "queued" && run.status !== "running") {
      return run;
    }
    await new Promise((r) => setTimeout(r, 1500));
  }
  throw new Error("Agent run timed out while polling");
}

export const api = {
  login: (email: string, password: string) =>
    req<AuthResponse>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }, false),
  register: (email: string, password: string, full_name: string) =>
    req<RegistrationResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, full_name }),
    }, false),
  listCases: () => req<Case[]>("/api/cases"),
  getCase: (id: string) => req<Case>(`/api/cases/${id}`),
  createCase: (b: CaseInput) => req<Case>("/api/cases", { method: "POST", body: JSON.stringify(b) }),
  events: (id: string) => req<AgentEvent[]>(`/api/cases/${id}/events`),
  workspace: (id: string) => req<Workspace>(`/api/cases/${id}/workspace`),
  deleteDocument: (caseId: string, docId: string) =>
    req<void>(`/api/cases/${caseId}/documents/${docId}`, { method: "DELETE" }),
  retryDocumentScan: (caseId: string, docId: string) =>
    req<DocumentItem>(`/api/cases/${caseId}/documents/${docId}/scan`, { method: "POST" }),
  downloadDocument: (caseId: string, docId: string) =>
    reqBlob(`/api/cases/${caseId}/documents/${docId}/file`),
  downloadPdf: (caseId: string) => reqBlob(`/api/cases/${caseId}/resolution/pdf`),
  investigate: (id: string) => req<{ run_id: string; status: string }>(`/api/cases/${id}/investigate`, { method: "POST" }),
  reanalyse: (id: string) => req<{ run_id: string; status: string }>(`/api/cases/${id}/reanalyse`, { method: "POST" }),
  pause: (id: string) => req<Record<string, unknown>>(`/api/cases/${id}/pause`, { method: "POST" }),
  resume: (id: string) => req<{ run_id: string; status: string }>(`/api/cases/${id}/resume`, { method: "POST" }),
  patchEvidence: (
    caseId: string,
    evId: string,
    body: { verification: string; value?: string; text?: string; user_note?: string }
  ) => req<Record<string, unknown>>(`/api/cases/${caseId}/evidence/${evId}`, { method: "PATCH", body: JSON.stringify(body) }),
  answerQuestion: (caseId: string, qId: string, answer: string) =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/questions/${qId}/answer`, {
      method: "POST",
      body: JSON.stringify({ answer }),
    }),
  resolveContradiction: (caseId: string, cId: string, chosen_value: string, resolution_note: string) =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/contradictions/${cId}/resolve`, {
      method: "POST",
      body: JSON.stringify({ chosen_value, resolution_note }),
    }),
  generateResolution: (id: string) =>
    req<Record<string, unknown>>(`/api/cases/${id}/resolution/generate`, { method: "POST" }),
  selectSolution: (id: string, desired_outcome: string) =>
    req<{ desired_outcome: string }>(`/api/cases/${id}/select-solution`, {
      method: "POST",
      body: JSON.stringify({ desired_outcome }),
    }),
  patchResolution: (caseId: string, actionId: string, content: string, recipient?: string, subject?: string) =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/resolution/${actionId}`, {
      method: "PATCH",
      body: JSON.stringify({ content, recipient, subject, approval_status: "edited" }),
    }),
  verifyResolution: (id: string) =>
    req<PackageVerification>(`/api/cases/${id}/resolution/verify`, { method: "POST" }),
  requestApproval: (
    caseId: string,
    action_id: string,
    recipient: string,
    channel: string,
    subject: string,
    attachment_ids: string[]
  ) =>
    req<ApprovalRequestResult>(`/api/cases/${caseId}/approvals/request`, {
      method: "POST",
      body: JSON.stringify({ action_id, recipient, channel, subject, attachment_ids }),
    }),
  decideApproval: (caseId: string, approvalId: string, decision: "approve" | "reject", note = "") =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/approvals/${approvalId}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, note }),
    }),
  executeApproval: (caseId: string, approvalId: string) =>
    req<{
      executed: boolean;
      mode: string;
      message: string;
      instructions?: Record<string, unknown>;
      approved_payload?: ApprovedActionPayload;
    }>(
      `/api/cases/${caseId}/approvals/${approvalId}/execute`,
      { method: "POST" }
    ),
  recordSubmission: (
    caseId: string,
    body: { channel: string; recipient: string; reference_number: string; notes: string }
  ) => req<SubmissionItem>(`/api/cases/${caseId}/submissions`, { method: "POST", body: JSON.stringify(body) }),
  recordResponse: (caseId: string, body: { sender: string; channel: string; raw_text: string }) =>
    req<ResponseItem>(`/api/cases/${caseId}/responses`, { method: "POST", body: JSON.stringify(body) }),
  createFollowup: (
    caseId: string,
    body: { title: string; scheduled_for: string; timezone: string; deadline_kind: string }
  ) => req<FollowupJobItem>(`/api/cases/${caseId}/followups`, { method: "POST", body: JSON.stringify(body) }),
  pauseFollowup: (caseId: string, jobId: string) =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/followups/${jobId}/pause`, { method: "POST" }),
  resumeFollowup: (caseId: string, jobId: string) =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/followups/${jobId}/resume`, { method: "POST" }),
  cancelFollowup: (caseId: string, jobId: string) =>
    req<Record<string, unknown>>(`/api/cases/${caseId}/followups/${jobId}/cancel`, { method: "POST" }),
  runDueFollowups: (caseId: string) =>
    req<{ processed: number }>(`/api/cases/${caseId}/followups/run-due`, { method: "POST" }),
  resolveCase: (caseId: string) => req<Record<string, unknown>>(`/api/cases/${caseId}/resolve`, { method: "POST" }),
  closeCase: (caseId: string) => req<Record<string, unknown>>(`/api/cases/${caseId}/close`, { method: "POST" }),
};
