import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const root = new URL("../", import.meta.url);
const authPage = readFileSync(new URL("src/pages/AuthPage.tsx", root), "utf8");
const casePage = readFileSync(new URL("src/pages/CasePage.tsx", root), "utf8");
const landingPage = readFileSync(new URL("src/pages/Landing.tsx", root), "utf8");
const authRouter = readFileSync(new URL("../../backend/app/routers/auth.py", import.meta.url), "utf8");

test("registration password minimum matches the backend", () => {
  assert.match(authPage, /minLength=\{registering \? 12 : 1\}/);
  assert.match(authRouter, /password: str = Field\(min_length=12, max_length=200\)/);
});

test("approval copy describes preparation rather than sending", () => {
  assert.match(casePage, /Next: Approve & Prepare/);
  assert.doesNotMatch(casePage, /Approve & Send/);
  assert.match(casePage, /review it and send it yourself/);
  assert.match(casePage, /Record your actual submission/);
  assert.match(casePage, /Complaint approved and prepared\./);
  assert.match(landingPage, /ClaimPilot prepares it; you submit it through the seller's channel/);
  assert.doesNotMatch(landingPage, /Nothing is sent without your approval/);
});
