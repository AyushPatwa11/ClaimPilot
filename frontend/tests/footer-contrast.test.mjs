import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const root = new URL("../", import.meta.url);
const css = readFileSync(new URL("src/index.css", root), "utf8");
const layout = readFileSync(new URL("src/components/Layout.tsx", root), "utf8");

function luminance(hexColor) {
  const channels = hexColor.match(/[0-9a-f]{2}/gi).map((part) => parseInt(part, 16) / 255);
  const linear = channels.map((channel) =>
    channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  );
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrastRatio(first, second) {
  const values = [luminance(first), luminance(second)].sort((a, b) => b - a);
  return (values[0] + 0.05) / (values[1] + 0.05);
}

test("dark-mode footer hover text meets WCAG AA normal-text contrast", () => {
  const background = css.match(/--color-surface:\s*(#[0-9a-f]{6})/i)?.[1];
  const hoverColor = css.match(/\.dark\s+\.footer-link:hover\s*\{\s*color:\s*(#[0-9a-f]{6})/i)?.[1];

  assert.ok(background, "dark footer surface color must remain explicit");
  assert.ok(hoverColor, "dark footer hover color must remain explicit");
  assert.match(layout, /className="footer-link[^"]*"/);
  assert.ok(contrastRatio(hoverColor, background) >= 4.5);
});
