import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, Briefcase, CheckCircle2, ExternalLink, Hourglass, MessageCircleQuestion, Plus } from "lucide-react";
import { api, Case } from "../api";

export default function Dashboard() {
  const [cases, setCases] = useState<Case[] | null>(null);
  const [error, setError] = useState("");
  const load = () => { setError(""); setCases(null); api.listCases().then(setCases).catch((e: Error) => setError(e.message)); };
  useEffect(load, []);

  const stats = cases ? [
    { label: "Total cases", n: cases.length, icon: Briefcase, c: "from-brand to-blue-400" },
    { label: "Active investigations", n: cases.filter((c) => c.status === "investigating").length, icon: Hourglass, c: "from-violet to-fuchsia-400" },
    { label: "Needs your input", n: cases.filter((c) => c.status === "needs_input").length, icon: MessageCircleQuestion, c: "from-amber-500 to-orange-400" },
    { label: "Completed packages", n: cases.filter((c) => c.status === "completed").length, icon: CheckCircle2, c: "from-teal to-emerald-400" },
  ] : [];

  return (
    <div className="mx-auto max-w-6xl px-4 py-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div><h1 className="text-2xl font-bold">Welcome back</h1><p className="muted text-sm">Your consumer cases at a glance.</p></div>
        <Link to="/new" className="btn-primary"><Plus size={16} /> New Case</Link>
      </div>
      {error && <div role="alert" className="mt-6 rounded-xl border border-red-300 bg-red-50 p-4 text-sm text-red-700 dark:border-red-400/30 dark:bg-red-400/10 dark:text-red-300">{error} <button onClick={load} className="ml-2 font-semibold underline">Retry</button></div>}
      {!cases && !error && (
        <>
          <p role="status" className="sr-only">Loading cases</p>
          <div aria-hidden="true" className="mt-6 grid gap-4 sm:grid-cols-4">{[0, 1, 2, 3].map((i) => <div key={i} className="card h-24 animate-pulse" />)}</div>
        </>
      )}
      {cases && (
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {stats.map(({ label, n, icon: I, c }) => (
            <div key={label} className="card flex items-center gap-4 p-5">
              <span className={`grid h-11 w-11 place-items-center rounded-xl bg-gradient-to-br text-white ${c}`}><I size={20} /></span>
              <div><div className="text-2xl font-bold">{n}</div><div className="muted text-xs">{label}</div></div>
            </div>
          ))}
        </div>
      )}
      <div className="mt-8 grid gap-6 lg:grid-cols-3">
        <section className="min-w-0 lg:col-span-2">
          <h2 className="font-semibold">Recent cases</h2>
          {cases && cases.length === 0 && (
            <div className="card mt-3 border-dashed p-10 text-center">
              <p className="muted">No cases yet. Start with the problem you want resolved.</p>
              <Link to="/new" className="btn-primary mt-4">Create your first case</Link>
            </div>
          )}
          <div className="mt-3 grid min-w-0 gap-3">
            {cases?.map((c) => (
              <Link key={c.id} to={`/cases/${c.id}`} className="card flex min-w-0 items-center justify-between gap-4 overflow-hidden p-5 transition hover:border-brand">
                <div className="min-w-0">
                  <div className="muted text-xs">{c.code} · {c.complaint_type.replace(/_/g, " ")}</div>
                  <div className="mt-1 truncate font-semibold">{c.title}</div>
                  <div className="muted mt-1 text-xs">Created {new Date(c.created_at).toLocaleDateString()} · Updated {new Date(c.updated_at).toLocaleDateString()}</div>
                </div>
                <div className="text-right">
                  <span className="rounded-full bg-slate-100 px-2 py-1 text-xs capitalize dark:bg-white/10">{c.status.replace("_", " ")}</span>
                  <div className="muted mt-2 text-xs">Readiness {c.readiness}/100</div>
                </div>
              </Link>
            ))}
          </div>
        </section>
        <aside className="space-y-4">
          <div className="rounded-2xl border border-amber-300 bg-amber-50 p-5 text-sm dark:border-amber-400/30 dark:bg-amber-400/10">
            <div className="flex items-center gap-2 font-semibold text-amber-800 dark:text-amber-200"><AlertTriangle size={16} /> Scam alert</div>
            <p className="mt-2 text-amber-900 dark:text-amber-100">Never call a customer-care number you found by searching. Use the company's own app or website. Never share an OTP.</p>
            <Link to="/#safety" className="mt-2 inline-block font-semibold text-amber-800 underline dark:text-amber-200">Read the safety guide</Link>
          </div>
          <div className="card p-5 text-sm">
            <div className="font-semibold">Official channels</div>
            <ul className="mt-3 space-y-2">
              {[["National Consumer Helpline (1915)", "https://consumerhelpline.gov.in"], ["e-Jagriti consumer portal", "https://e-jagriti.gov.in"], ["Report cyber fraud (1930)", "https://cybercrime.gov.in"]].map(([l, u]) => (
                <li key={l}><a href={u} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-brand hover:underline dark:text-teal">{l} <ExternalLink size={12} /></a></li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </div>
  );
}
