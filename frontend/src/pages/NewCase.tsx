import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";

const TYPES = [
  ["warranty", "Warranty / repair"], ["defective_product", "Defective product"], ["return", "Product return"],
  ["delayed_refund", "Delayed refund"], ["delivery", "Missing / delayed delivery"],
  ["repeated_repair", "Repeated repair failures"], ["subscription", "Subscription / service"],
];
const field = "input";

export default function NewCase() {
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const amount = String(f.get("amount") ?? "");
    setBusy(true); setError("");
    try {
      const c = await api.createCase({
        complaint_type: String(f.get("complaint_type")),
        product: String(f.get("product")).trim(),
        seller: String(f.get("seller") ?? "").trim(),
        purchase_date: String(f.get("purchase_date") ?? "") || null,
        amount: amount ? Number(amount) : null,
        description: String(f.get("description")).trim(),
        desired_outcome: String(f.get("desired_outcome") ?? "").trim(),
      });
      nav(`/cases/${c.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} aria-busy={busy} className="card mx-auto my-10 max-w-2xl space-y-4 p-6 sm:p-8">
      <h1 className="text-2xl font-bold">New Case</h1>
      <p className="muted text-sm">Tell us what happened. Never include OTPs, card numbers or passwords here.</p>
      {busy && <p role="status" className="sr-only">Creating case…</p>}
      <label className="block text-sm font-medium">Complaint type
        <select name="complaint_type" className={field} required>
          {TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </label>
      <label className="block text-sm font-medium">Product / service
        <input name="product" className={field} required maxLength={200} />
      </label>
      <div className="grid gap-4 sm:grid-cols-3">
        <label className="block text-sm font-medium">Company / seller
          <input name="seller" className={field} maxLength={200} /></label>
        <label className="block text-sm font-medium">Purchase date
          <input name="purchase_date" type="date" className={field} /></label>
        <label className="block text-sm font-medium">Amount (₹)
          <input name="amount" type="number" min="0" step="0.01" className={field} /></label>
      </div>
      <label className="block text-sm font-medium">Problem description
        <textarea name="description" rows={4} minLength={10} maxLength={5000} required className={field} />
      </label>
      <label className="block text-sm font-medium">Desired outcome
        <input name="desired_outcome" className={field} maxLength={1000} /></label>
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-400/10 dark:text-red-300">{error}</p>}
      <div className="flex gap-3">
        <button type="submit" disabled={busy} className="btn-primary">
          {busy ? "Creating…" : "Create Case"}
        </button>
        <button type="button" onClick={() => nav(-1)} className="btn-ghost">Cancel</button>
      </div>
    </form>
  );
}
