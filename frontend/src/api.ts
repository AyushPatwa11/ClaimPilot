const BASE = import.meta.env.VITE_API_URL ?? "";

export type Case = {
  id: string; code: string; title: string; complaint_type: string; product: string;
  seller: string; purchase_date: string | null; amount: number | null;
  description: string; desired_outcome: string; status: string; readiness: number;
  created_at: string; updated_at: string;
  documents: { id: string; filename: string; doc_type: string; size_bytes: number }[];
};
export type CaseInput = {
  complaint_type: string; product: string; seller: string; purchase_date: string | null;
  amount: number | null; description: string; desired_outcome: string;
};
export type AgentEvent = {
  id: string; event_type: string; message: string; data: Record<string, unknown> | null; created_at: string;
};

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new Error("Cannot reach the server. Is the backend running on port 8000?");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const d = body?.detail;
    throw new Error(typeof d === "string" ? d : d ? "Please check the form fields." : `Request failed (${res.status})`);
  }
  return res.json();
}

export const api = {
  listCases: () => req<Case[]>("/api/cases"),
  getCase: (id: string) => req<Case>(`/api/cases/${id}`),
  createCase: (b: CaseInput) => req<Case>("/api/cases", { method: "POST", body: JSON.stringify(b) }),
  events: (id: string) => req<AgentEvent[]>(`/api/cases/${id}/events`),
};
