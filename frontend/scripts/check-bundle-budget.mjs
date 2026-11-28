/**
 * Enforce the first-load JS/CSS budget.
 *
 * The lazy page/ReportPanel chunks are intentionally excluded: only the entry
 * script, modulepreload links and the stylesheet block first paint.
 */
import { readFileSync } from "node:fs";
import path from "node:path";
import { gzipSync } from "node:zlib";

const DIST = path.resolve("dist");
const ENTRY_LIMIT_KB = Number(process.env.MAX_ENTRY_KB ?? "70");
const TOTAL_LIMIT_KB = Number(process.env.MAX_TOTAL_KB ?? "80");

function gzipKb(file) {
  return gzipSync(readFileSync(path.join(DIST, file))).length / 1024;
}

const html = readFileSync(path.join(DIST, "index.html"), "utf8");
const entry = new Set();
const initial = new Set();

for (const match of html.matchAll(/<script[^>]+src="([^"]+\.js)"/g)) {
  entry.add(match[1]);
  initial.add(match[1]);
}
for (const match of html.matchAll(/<link[^>]+href="([^"]+\.(?:js|css))"/g)) {
  initial.add(match[1]);
}

if (entry.size === 0) {
  console.error("bundle budget: no entry script found in dist/index.html");
  process.exit(1);
}

const rows = [...initial].sort().map((file) => ({ file, kb: gzipKb(file) }));
const entryKb = [...entry].reduce((sum, file) => sum + gzipKb(file), 0);
const totalKb = rows.reduce((sum, row) => sum + row.kb, 0);

for (const row of rows) {
  console.log(`${row.file}  ${row.kb.toFixed(2)} kB gzip`);
}
console.log(
  `initial: entry ${entryKb.toFixed(2)} kB / total ${totalKb.toFixed(2)} kB gzip ` +
    `(budget ${ENTRY_LIMIT_KB} / ${TOTAL_LIMIT_KB})`,
);

if (entryKb > ENTRY_LIMIT_KB || totalKb > TOTAL_LIMIT_KB) {
  console.error("bundle budget: FAIL");
  process.exit(1);
}
console.log("bundle budget: PASS");
