import { ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  AlertTriangle, ArrowRight, CheckCircle2, ExternalLink, FileSearch, Phone, ShieldAlert, ShieldCheck, Workflow, Clock,
} from "lucide-react";
import {
  CASE_TYPES, FEATURES, INCIDENTS, NEWS, PLATFORM_COMPLAINTS, SAFETY_RULES, SECTOR_REFUNDS, STATS, Src,
} from "../data";

function Reveal({ children, delay = 0 }: { children: ReactNode; delay?: number }) {
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, margin: "-40px" }} transition={{ duration: 0.45, delay }}>
      {children}
    </motion.div>
  );
}

function Section({ id, eyebrow, title, sub, children }: { id?: string; eyebrow: string; title: string; sub?: string; children: ReactNode }) {
  return (
    <section id={id} className="mx-auto max-w-6xl px-4 py-16">
      <div className="mb-10 max-w-2xl">
        <div className="eyebrow">{eyebrow}</div>
        <h2 className="mt-2 text-3xl font-bold tracking-tight">{title}</h2>
        {sub && <p className="muted mt-3">{sub}</p>}
      </div>
      {children}
    </section>
  );
}

const SrcLink = ({ src }: { src: Src }) => (
  <a href={src.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-brand hover:underline dark:text-teal">
    {src.label} <ExternalLink size={11} />
  </a>
);

function Hero() {
  return (
    <section className="relative isolate overflow-hidden bg-navy text-white">
      <video className="absolute inset-0 -z-20 h-full w-full object-cover motion-reduce:hidden" autoPlay muted loop playsInline poster="/hero-poster.jpg" aria-hidden>
        <source src="/hero.mp4" type="video/mp4" />
      </video>
      <img src="/hero-poster.jpg" alt="" className="absolute inset-0 -z-30 h-full w-full object-cover" />
      <div className="absolute inset-0 -z-10 bg-gradient-to-r from-navy/95 via-navy/70 to-navy/35" />
      <div className="absolute inset-0 -z-10 bg-gradient-to-b from-navy/50 via-transparent to-navy" />
      <div className="mx-auto grid max-w-6xl items-center gap-12 px-4 py-20 lg:grid-cols-2 lg:py-28">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1 text-xs font-medium backdrop-blur">
            <span className="h-2 w-2 rounded-full bg-teal" /> Consumer resolution agent · built for India
          </div>
          <motion.h1 initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} className="mt-5 text-4xl font-bold leading-tight tracking-tight sm:text-5xl">
            Don't chase resolutions. Let ClaimPilot handle the process.
          </motion.h1>
          <p className="mt-5 max-w-xl text-lg text-slate-200">
            Upload your invoice, warranty and chats. ClaimPilot organises the evidence, spots gaps and contradictions, and prepares a complaint package you review and approve. We prepare; the company or authority decides.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/new" className="btn-primary">Start a Resolution <ArrowRight size={16} /></Link>
            <Link to="/dashboard" className="inline-flex items-center rounded-xl border border-white/30 bg-white/10 px-5 py-2.5 text-sm font-semibold backdrop-blur hover:bg-white/20">View my cases</Link>
          </div>
          <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate-300">
            <span className="inline-flex items-center gap-2"><CheckCircle2 size={14} className="text-teal" /> Never asks for OTP or card details</span>
            <span className="inline-flex items-center gap-2"><CheckCircle2 size={14} className="text-teal" /> You approve every action</span>
          </div>
        </div>
        <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 }} className="rounded-2xl border border-white/15 bg-white/10 p-5 shadow-2xl backdrop-blur-md">
          <div className="flex items-center justify-between text-xs text-slate-300">
            <span>Example case · Laptop warranty</span><span className="rounded-full bg-amber-400/20 px-2 py-0.5 text-amber-200">Illustrative preview</span>
          </div>
          <ul className="mt-4 space-y-3 text-sm">
            {[
              ["Read invoice and warranty", "done"], ["Extract purchase date and amount", "done"],
              ["Match policy clauses", "done"], ["Check service report for exclusions", "active"], ["Prepare complaint letter", "todo"],
            ].map(([t, s]) => (
              <li key={t} className="flex items-center gap-3">
                <span className={`grid h-5 w-5 place-items-center rounded-full text-[10px] ${s === "done" ? "bg-teal text-navy" : s === "active" ? "animate-pulse bg-brand" : "bg-white/15"}`}>{s === "done" ? "✓" : ""}</span>
                <span className={s === "todo" ? "text-slate-400" : ""}>{t}</span>
              </li>
            ))}
          </ul>
          <div className="mt-5 rounded-xl border border-amber-300/30 bg-amber-400/10 p-3 text-xs text-amber-100">
            <b>Replanning:</b> a new service report was added, so the earlier warranty conclusion is being re-checked.
          </div>
        </motion.div>
      </div>
    </section>
  );
}

function ScamTicker() {
  const items = ["Never search Google for a customer-care number", "No genuine refund needs your OTP or UPI PIN", "Report cyber fraud: call 1930 or visit cybercrime.gov.in", "National Consumer Helpline: 1915"];
  const row = [...items, ...items];
  return (
    <div className="overflow-hidden border-y border-amber-300/50 bg-amber-100 py-2 text-sm font-medium text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-200">
      <div className="ticker flex w-max gap-12 whitespace-nowrap">
        {row.map((t, i) => <span key={i} className="inline-flex items-center gap-2"><AlertTriangle size={14} /> {t}</span>)}
      </div>
    </div>
  );
}

export default function Landing() {
  const maxP = PLATFORM_COMPLAINTS[0].n;
  const maxS = SECTOR_REFUNDS[0].crore;
  return (
    <div>
      <Hero />
      <ScamTicker />

      <Section eyebrow="The problem" title="Consumer complaints are exploding, and so are the scams that follow them">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STATS.map((s, i) => (
            <Reveal key={s.value} delay={i * 0.06}>
              <div className="card h-full p-5">
                <div className="bg-gradient-to-r from-brand to-violet bg-clip-text text-3xl font-bold text-transparent">{s.value}</div>
                <p className="muted mt-2 text-sm">{s.label}</p>
                <div className="mt-3"><SrcLink src={s.src} /></div>
              </div>
            </Reveal>
          ))}
        </div>
      </Section>

      <Section id="how" eyebrow="How it works" title="Upload. Investigate. Resolve." sub="A single agent follows a transparent process and shows its work.">
        <div className="grid gap-4 md:grid-cols-3">
          {[[FileSearch, "1 · Upload", "Add the invoice, warranty, support chats, service reports and photos."],
            [Workflow, "2 · Investigate", "The agent extracts facts, finds policy clauses, flags missing evidence and contradictions, and re-plans when new evidence arrives."],
            [ShieldCheck, "3 · Resolve", "Review a verified complaint letter, follow-up and escalation draft. Nothing is sent without your approval."]].map(([Icon, t, d], i) => {
            const I = Icon as typeof FileSearch;
            return (
              <Reveal key={String(t)} delay={i * 0.08}>
                <div className="card h-full p-6">
                  <span className="grid h-11 w-11 place-items-center rounded-xl bg-gradient-to-br from-brand to-violet text-white"><I size={20} /></span>
                  <h3 className="mt-4 text-lg font-semibold">{String(t)}</h3>
                  <p className="muted mt-2 text-sm">{String(d)}</p>
                </div>
              </Reveal>
            );
          })}
        </div>
      </Section>

      <Section id="features" eyebrow="Features" title="What ClaimPilot does, and what is still being built" sub="Status is shown honestly so you know what works today.">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map((f, i) => (
            <Reveal key={f.title} delay={(i % 4) * 0.05}>
              <div className="card h-full p-5">
                <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold ${f.live ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300" : "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-slate-300"}`}>
                  {f.live ? <><CheckCircle2 size={11} /> Live</> : <><Clock size={11} /> In development</>}
                </span>
                <h3 className="mt-3 font-semibold">{f.title}</h3>
                <p className="muted mt-1 text-sm">{f.text}</p>
              </div>
            </Reveal>
          ))}
        </div>
        <div className="mt-8 flex flex-wrap gap-2">
          {CASE_TYPES.map((c) => <span key={c} className="rounded-full border border-slate-300 bg-white px-3 py-1 text-sm dark:border-white/15 dark:bg-surface">{c}</span>)}
        </div>
      </Section>

      <Section id="data" eyebrow="Real data" title="Where Indian consumers are filing complaints" sub="Figures from public government releases and news reports. Counts are complaints registered on the National Consumer Helpline, not proof of wrongdoing by any company.">
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="card p-6">
            <h3 className="font-semibold">Most-complained-about platforms, 2025</h3>
            <div className="mt-4 space-y-3">
              {PLATFORM_COMPLAINTS.map((p) => (
                <div key={p.name}>
                  <div className="flex justify-between text-sm"><span>{p.name}</span><span className="muted">{p.n.toLocaleString("en-IN")}</span></div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100 dark:bg-white/10"><div className="h-2 rounded-full bg-gradient-to-r from-brand to-violet" style={{ width: `${(p.n / maxP) * 100}%` }} /></div>
                </div>
              ))}
            </div>
            <div className="mt-4 text-xs"><SrcLink src={STATS[1].src} /></div>
          </div>
          <div className="card p-6">
            <h3 className="font-semibold">Refunds facilitated by NCH, by sector (₹ crore)</h3>
            <div className="mt-4 space-y-3">
              {SECTOR_REFUNDS.map((s) => (
                <div key={s.sector}>
                  <div className="flex justify-between text-sm"><span>{s.sector}</span><span className="muted">₹{s.crore} cr · {s.grievances.toLocaleString("en-IN")} cases</span></div>
                  <div className="mt-1 h-2 rounded-full bg-slate-100 dark:bg-white/10"><div className="h-2 rounded-full bg-gradient-to-r from-teal to-brand" style={{ width: `${(s.crore / maxS) * 100}%` }} /></div>
                </div>
              ))}
            </div>
            <div className="mt-4 text-xs"><SrcLink src={STATS[2].src} /> · <SrcLink src={{ label: "PIB release", url: "https://pib.gov.in/PressReleasePage.aspx?PRID=2229099" }} /></div>
          </div>
        </div>
      </Section>

      <section id="safety" className="bg-amber-50 py-16 dark:bg-amber-400/5">
        <div className="mx-auto max-w-6xl px-4">
          <div className="mb-10 flex items-start gap-4">
            <span className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-amber-500 text-white"><ShieldAlert /></span>
            <div>
              <div className="text-xs font-semibold uppercase tracking-widest text-amber-700 dark:text-amber-300">Scam warning</div>
              <h2 className="mt-1 text-3xl font-bold tracking-tight">Fake customer-care numbers are draining refund seekers</h2>
              <p className="muted mt-3 max-w-3xl">
                Scammers wait for people with a genuine problem, such as a delayed refund or a damaged item. They place fake helplines in search results and listings, then ask for OTPs, links or remote access. ClaimPilot will <b>never</b> ask for your OTP, PIN, CVV, card number or any payment.
              </p>
            </div>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="card p-6">
              <h3 className="font-semibold">Stay safe: 5 rules</h3>
              <ol className="mt-4 space-y-3 text-sm">
                {SAFETY_RULES.map((r, i) => (
                  <li key={r} className="flex gap-3"><span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-amber-500 text-xs font-bold text-white">{i + 1}</span>{r}</li>
                ))}
              </ol>
              <div className="mt-5 flex flex-wrap gap-2 text-sm">
                <a href="https://cybercrime.gov.in" target="_blank" rel="noreferrer" className="btn-ghost"><Phone size={14} /> Report fraud · 1930</a>
                <a href="https://consumerhelpline.gov.in" target="_blank" rel="noreferrer" className="btn-ghost">NCH · 1915</a>
              </div>
            </div>
            <div className="card p-6">
              <h3 className="font-semibold">How the typical scam unfolds</h3>
              <p className="muted mt-1 text-xs">Illustrative walkthrough based on patterns described by I4C / CyberDost and cybercrime advisories.</p>
              <ol className="mt-4 space-y-3 text-sm">
                {["Your refund is delayed or an item arrives damaged.", "You search online for the company's helpline and call a top result.", "A 'support executive' sounds helpful and says the refund needs verification.", "You get a WhatsApp link, QR code, or are asked for an OTP or screen sharing.", "Money leaves your account. Speed matters: call 1930 immediately."].map((s, i) => (
                  <li key={s} className="flex gap-3"><span className="mt-0.5 text-amber-600 dark:text-amber-300">{i + 1}.</span>{s}</li>
                ))}
              </ol>
              <div className="mt-4 flex gap-3 text-xs"><SrcLink src={SOURCES_STORY} /><SrcLink src={SOURCES_SBI} /></div>
            </div>
          </div>
        </div>
      </section>

      <Section id="news" eyebrow="Real incidents & news" title="What's happening right now" sub="Reported incidents and official updates, each linked to its source.">
        <div className="grid gap-4 lg:grid-cols-3">
          <div className="grid gap-4 lg:col-span-2 sm:grid-cols-2">
            {INCIDENTS.map((n, i) => (
              <Reveal key={n.title} delay={(i % 2) * 0.05}>
                <article className="card h-full p-5">
                  <div className="flex items-center justify-between text-xs">
                    <span className={`rounded-full px-2 py-0.5 font-semibold ${n.tag === "Resolved case" ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300" : "bg-amber-100 text-amber-800 dark:bg-amber-400/15 dark:text-amber-200"}`}>{n.tag}</span>
                    <span className="muted">{n.date}</span>
                  </div>
                  <h3 className="mt-3 font-semibold leading-snug">{n.title}</h3>
                  <p className="muted mt-2 text-sm">{n.text}</p>
                  <div className="mt-3"><SrcLink src={n.src} /></div>
                </article>
              </Reveal>
            ))}
          </div>
          <aside className="card p-5">
            <h3 className="font-semibold">Latest updates</h3>
            <ul className="mt-4 divide-y divide-slate-200 dark:divide-white/10">
              {NEWS.map((n) => (
                <li key={n.title} className="py-3 text-sm">
                  <div className="muted text-xs">{n.date}</div>
                  <p className="mt-1">{n.title}</p>
                  <div className="mt-1"><SrcLink src={n.src} /></div>
                </li>
              ))}
            </ul>
          </aside>
        </div>
      </Section>

      <section className="mx-auto max-w-6xl px-4 pb-20">
        <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-brand via-violet to-teal p-10 text-center text-white">
          <h2 className="text-3xl font-bold">Have a problem with a purchase?</h2>
          <p className="mx-auto mt-3 max-w-xl text-white/90">Start a case in a minute. Your evidence stays organised, and you stay in control.</p>
          <Link to="/new" className="mt-6 inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3 font-semibold text-navy hover:bg-slate-100">Start a Resolution <ArrowRight size={16} /></Link>
        </div>
      </section>
    </div>
  );
}

const SOURCES_STORY: Src = { label: "Storyboard18", url: "https://www.storyboard18.com/digital/refund-delays-become-new-bait-for-cyber-fraud-targeting-online-shoppers-89185.htm" };
const SOURCES_SBI: Src = { label: "SBI advisory", url: "https://menafn.com/1111854721/Dont-Fall-Prey-To-Cyber-Frauds-Searching-For-Bank-Customer-Care-Numbers-Warning-From-SBI-Heres-How-To-Stay-Safe" };
