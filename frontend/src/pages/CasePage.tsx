import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, ExternalLink, FileText, Gauge } from "lucide-react";
import { api, AgentEvent, Case } from "../api";

export default function CasePage() {
  const { id = "" } = useParams();
  const [c, setC] = useState<Case | null>(null);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    Promise.all([api.getCase(id), api.events(id)]).then(([cs, ev]) => { setC(cs); setEvents(ev); }).catch((e: Error) => setError(e.message));
  }, [id]);

  if (error) return <div className="p-10 text-center text-red-600">{error} <Link to="/dashboard" className="underline">Back</Link></div>;
  if (!c) return <div className="muted p-10 text-center">Loading…</div>;

  const missing = [!c.purchase_date && "Purchase date", c.amount == null && "Purchase amount", !c.seller && "Seller name", !c.desired_outcome && "Desired outcome"].filter(Boolean) as string[];

  return (
    <div className="mx-auto grid max-w-6xl gap-6 px-4 py-10 lg:grid-cols-3">
      <aside className="card p-5">
        <div className="muted text-xs">{c.code}</div>
        <h1 className="mt-1 text-xl font-bold">{c.title}</h1>
        <span className="mt-2 inline-block rounded-full bg-slate-100 px-2 py-1 text-xs capitalize dark:bg-white/10">{c.status.replace("_", " ")}</span>
        <dl className="mt-4 space-y-3 text-sm">
          {([["Seller", c.seller || "—"], ["Purchase date", c.purchase_date ?? "—"], ["Amount", c.amount != null ? `₹${c.amount.toLocaleString("en-IN")}` : "—"], ["Problem", c.description], ["Desired outcome", c.desired_outcome || "—"]] as const).map(([k, v]) => (
            <div key={k}><dt className="muted text-xs">{k}</dt><dd>{v}</dd></div>
          ))}
        </dl>
      </aside>
      <section className="space-y-6 lg:col-span-2">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="card p-5">
            <div className="flex items-center gap-2 font-semibold"><Gauge size={16} className="text-brand" /> Readiness</div>
            <div className="mt-2 text-3xl font-bold">{c.readiness}<span className="muted text-base">/100</span></div>
            <p className="muted mt-1 text-xs">Measures case preparation, not the chance of winning. Scoring arrives with the agent module.</p>
          </div>
          <div className="card p-5">
            <div className="flex items-center gap-2 font-semibold"><FileText size={16} className="text-violet" /> Documents ({c.documents.length})</div>
            <p className="muted mt-2 text-sm">{c.documents.length ? c.documents.map((d) => d.filename).join(", ") : "No documents yet. Uploads arrive in the next module."}</p>
          </div>
        </div>
        {missing.length > 0 && (
          <div className="rounded-2xl border border-amber-300 bg-amber-50 p-5 text-sm dark:border-amber-400/30 dark:bg-amber-400/10">
            <div className="flex items-center gap-2 font-semibold text-amber-800 dark:text-amber-200"><AlertTriangle size={16} /> Missing information</div>
            <p className="mt-1 text-amber-900 dark:text-amber-100">Adding these will make the case stronger: {missing.join(", ")}.</p>
          </div>
        )}
        <div className="card p-5">
          <h2 className="font-semibold">Activity</h2>
          <ol className="mt-4 space-y-3">
            {events.map((e) => (
              <li key={e.id} className="border-l-2 border-brand pl-3 text-sm">
                <div>{e.message}</div>
                <div className="muted text-xs">{new Date(e.created_at).toLocaleString()}</div>
              </li>
            ))}
          </ol>
        </div>
        <div className="card p-5 text-sm">
          <div className="font-semibold">Need to escalate now?</div>
          <p className="muted mt-1">You can contact the official channels directly while ClaimPilot's agent is being built.</p>
          <div className="mt-3 flex flex-wrap gap-3">
            {[["National Consumer Helpline", "https://consumerhelpline.gov.in"], ["e-Jagriti", "https://e-jagriti.gov.in"]].map(([l, u]) => (
              <a key={l} href={u} target="_blank" rel="noreferrer" className="btn-ghost">{l} <ExternalLink size={13} /></a>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
