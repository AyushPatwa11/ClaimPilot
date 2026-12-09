import { FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

export default function AuthPage() {
  const [registering, setRegistering] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { login, register } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const requestedDestination = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname;
  const destination = requestedDestination === "/dashboard" || requestedDestination === "/new"
    ? requestedDestination
    : requestedDestination && /^\/cases\/[0-9a-f-]{36}$/i.test(requestedDestination)
      ? requestedDestination
      : "/dashboard";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const email = String(form.get("email") ?? "").trim();
      const password = String(form.get("password") ?? "");
      if (registering) {
        await register(email, password, String(form.get("full_name") ?? "").trim());
      } else {
        await login(email, password);
      }
      navigate(destination, { replace: true });
    } catch (reason) {
      setError((reason as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card mx-auto my-12 max-w-md space-y-4 p-6 sm:p-8">
      <h1 className="text-2xl font-bold">{registering ? "Create your account" : "Sign in"}</h1>
      <p className="muted text-sm">Your sign-in session stays in memory and ends when you reload or close this page.</p>
      {registering && (
        <label className="block text-sm font-medium">Full name
          <input name="full_name" autoComplete="name" maxLength={200} className="input mt-1" />
        </label>
      )}
      <label className="block text-sm font-medium">Email
        <input name="email" type="email" autoComplete="email" required maxLength={200} className="input mt-1" />
      </label>
      <label className="block text-sm font-medium">Password
        <input
          name="password"
          type="password"
          autoComplete={registering ? "new-password" : "current-password"}
          required
          minLength={registering ? 6 : 1}
          maxLength={200}
          className="input mt-1"
        />
      </label>
      {error && <p role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-400/10 dark:text-red-300">{error}</p>}
      <button type="submit" disabled={busy} className="btn-primary w-full">
        {busy ? "Please wait…" : registering ? "Register" : "Sign in"}
      </button>
      <p className="muted text-center text-sm">
        {registering ? "Already have an account?" : "New to ClaimPilot?"}{" "}
        <button type="button" className="text-brand underline" onClick={() => { setRegistering(!registering); setError(""); }}>
          {registering ? "Sign in" : "Create account"}
        </button>
      </p>
      <Link to="/" className="block text-center text-sm text-brand hover:underline">Back to home</Link>
    </form>
  );
}
