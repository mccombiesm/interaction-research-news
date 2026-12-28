// Weekly review of ratings:  node feedback-report.mjs
// Reads the ratings from Cloudflare with your Wrangler login and looks for patterns.
// It only reports. Rules in worker.js are changed by hand, after you agree.
// Add --local to read the local test data instead.
import { execFileSync } from "node:child_process";

const MINIMUM = 3; // articles that must agree before anything counts as a pattern
const where = process.argv.includes("--local") ? "--local" : "--remote";

function kv(...args) {
  return execFileSync("npx", ["wrangler", "kv", "key", ...args, "--binding", "NEWS", where], {
    encoding: "utf8",
    env: { ...process.env, WRANGLER_HIDE_BANNER: "true" },
    stdio: ["ignore", "pipe", "inherit"],
  });
}

const names = JSON.parse(kv("list", "--prefix", "fb:"));
const records = names.map(({ name }) => JSON.parse(kv("get", name, "--text")));
const count = { more: 0, less: 0, never: 0 };
for (const r of records) count[r.rating]++;
console.log(`${records.length} rated articles: ${count.more} more, ${count.less} less, ${count.never} nothing like this\n`);

const STOP = new Set("about after among analysis and are between during for from into language of on second study the their this through toward towards using with within".split(" "));
const groups = new Map();
for (const r of records) {
  const words = r.title.toLowerCase().match(/\p{L}{4,}|l2|l1/gu) || [];
  const features = [
    `journal: ${r.journal}`,
    ...r.tags.map((t) => `topic: ${t}`),
    ...[...new Set(words)].filter((w) => !STOP.has(w)).map((w) => `title word: ${w}`),
  ];
  for (const feature of features) {
    const group = groups.get(feature) || { up: 0, down: 0 };
    group[r.rating === "more" ? "up" : "down"]++;
    groups.set(feature, group);
  }
}

const patterns = [...groups]
  .filter(([, g]) => Math.max(g.up, g.down) >= MINIMUM)
  .sort(([, a], [, b]) => Math.abs(b.up - b.down) - Math.abs(a.up - a.down));
console.log(`Patterns (at least ${MINIMUM} articles agreeing):`);
for (const [feature, g] of patterns) {
  const lean = g.up >= 3 * g.down ? "wants more" : g.down >= 3 * g.up ? "wants less" : "mixed, leave alone";
  console.log(`  ${feature}: ${g.up} up, ${g.down} down -> ${lean}`);
}
if (!patterns.length) console.log("  none yet. Single ratings are not enough to change a rule.");

console.log("\nRated articles:");
for (const r of records.sort((a, b) => a.rating.localeCompare(b.rating))) {
  console.log(`  [${r.rating}] ${r.title} (${r.journal})`);
}
