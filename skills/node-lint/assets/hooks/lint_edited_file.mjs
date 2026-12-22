#!/usr/bin/env node
// PostToolUse hook (matcher: Edit|Write): lint ONLY the file just edited, read-only.
// Exit 2 feeds the findings back to the agent; the edit already happened. Never
// rewrites the file (a fix here invalidates the agent's next Edit). Uses the linters
// installed in the project's node_modules/.bin - no npx, no downloads. Node built-ins only.
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, realpathSync } from "node:fs";
import { dirname, isAbsolute, join, relative, resolve, sep } from "node:path";

const EXT = /\.(c|m)?(j|t)sx?$|\.jsonc?$|\.css$/;
// ponytail: fixed output cap; a linter printing more than this is skipped, not failed.
const MAX_OUTPUT = 64 * 1024 * 1024;
const TIMEOUT_MS = 8000; // per tool; keep the settings.json timeout above the sum

let payload;
try {
  payload = JSON.parse(readFileSync(0, "utf8"));
} catch {
  process.exit(0); // unparseable event: never block on our own bug
}
const projectDir = resolve(process.env.CLAUDE_PROJECT_DIR || process.cwd());
let file = payload?.tool_input?.file_path ?? "";
if (!EXT.test(file)) process.exit(0);
if (!isAbsolute(file)) file = join(typeof payload.cwd === "string" ? payload.cwd : projectDir, file);
file = resolve(file);
if (!existsSync(file) || file.includes("/node_modules/")) process.exit(0);

// How far up configs and binaries count: the project, or - when the agent works in a
// linked git worktree, where CLAUDE_PROJECT_DIR keeps naming the first checkout - the same
// directory inside that worktree. Any other file is not ours to lint: skip it. Real paths
// throughout, so a symlink out of the project does not count as inside.
function within(dir, path) {
  const rel = relative(dir, path);
  return rel !== ".." && !rel.startsWith(`..${sep}`) && !isAbsolute(rel);
}
function boundary(project) {
  if (within(project, file)) return project;
  const git = (cwd, arg) => {
    const r = spawnSync("git", ["-C", cwd, "rev-parse", "--path-format=absolute", arg], { encoding: "utf8", timeout: 5000 });
    return r.status === 0 ? r.stdout.trim() : "";
  };
  const common = git(project, "--git-common-dir");
  if (!common || common !== git(dirname(file), "--git-common-dir")) process.exit(0);
  const twin = join(git(dirname(file), "--show-toplevel"), relative(git(project, "--show-toplevel"), project));
  if (!within(twin, file)) process.exit(0);
  return twin;
}
file = realpathSync(file);
const root = boundary(realpathSync(projectDir));
// The edited file's directory and every parent up to the root, nearest first.
const dirs = [];
for (let dir = dirname(file); ; dir = dirname(dir)) {
  dirs.push(dir);
  if (dir === root || dir === dirname(dir)) break;
}

// The nearest package (monorepo workspace) that has a node_modules/.bin wins.
function findBin(name) {
  for (const dir of dirs) {
    const bin = join(dir, "node_modules", ".bin", name);
    if (existsSync(bin)) return { bin, cwd: dir };
  }
  return null;
}
// Config files count from the edited file's directory up to the project root, so a
// workspace-local biome.json / eslint.config.* in a monorepo is seen.
function has(...names) {
  return dirs.some((dir) => names.some((n) => existsSync(join(dir, n))));
}
const isCode = /\.(c|m)?(j|t)sx?$/.test(file);

const checks = [];
if (has("biome.json", "biome.jsonc")) {
  // --no-errors-on-unmatched: editing a file Biome is configured to ignore is not a finding.
  checks.push(["biome", ["ci", "--error-on-warnings", "--no-errors-on-unmatched", "--colors=off", file]]);
}
if (isCode && has(...["js", "mjs", "cjs", "ts", "mts", "cts"].map((e) => `eslint.config.${e}`))) {
  checks.push(["eslint", ["--max-warnings=0", "--no-warn-ignored", file]]);
}
const PRETTIER = [
  ".prettierrc", ".prettierrc.json", ".prettierrc.json5", ".prettierrc.yml", ".prettierrc.yaml", ".prettierrc.toml",
  ".prettierrc.js", ".prettierrc.cjs", ".prettierrc.mjs", "prettier.config.js", "prettier.config.cjs", "prettier.config.mjs",
];
// Prettier can also be configured by a "prettier" key in the nearest package.json.
function prettierInPackageJson() {
  for (const dir of dirs) {
    const pkg = join(dir, "package.json");
    if (existsSync(pkg)) {
      // Like Prettier itself: a package.json without the key is not a hit, keep walking.
      try {
        if ("prettier" in JSON.parse(readFileSync(pkg, "utf8"))) return true;
      } catch {
        // unreadable package.json: keep walking
      }
    }
  }
  return false;
}
if (has(...PRETTIER) || prettierInPackageJson()) {
  checks.push(["prettier", ["--check", "--ignore-unknown", file]]);
}
// Oxlint only untyped here: typed rules need the whole program and belong to the Stop
// gate (`npm run lint`). `typeAware: true` in the config would run them on every edit.
const oxlintConfigs = dirs.flatMap((dir) => [".oxlintrc.json", "oxlint.config.ts"].map((n) => join(dir, n))).filter((p) => existsSync(p));
const typedByConfig = oxlintConfigs.some((p) => /typeAware["']?\s*:\s*true/.test(readFileSync(p, "utf8")));
if (isCode && oxlintConfigs.length > 0 && !typedByConfig && !has("biome.json", "biome.jsonc")) {
  checks.push(["oxlint", ["--deny-warnings", file]]);
}

const problems = [];
const unfinished = [];
for (const [name, args] of checks) {
  const found = findBin(name);
  if (!found) continue; // tool not installed here: CI still enforces
  // Relative to the tool's cwd: ignore globs (dist/, generated code) match relative
  // paths, and an absolute path can bypass them.
  const rel = relative(found.cwd, file);
  // A leading "-" would be read as an option, hence "./".
  const argv = args.map((a) => (a === file ? (rel.startsWith("-") ? `./${rel}` : rel) : a));
  const run = spawnSync(found.bin, argv, { cwd: found.cwd, encoding: "utf8", timeout: TIMEOUT_MS, maxBuffer: MAX_OUTPUT });
  if (run.error || run.status === null) {
    unfinished.push(name); // could not run / timed out: tooling, not a finding in the file
    continue;
  }
  if (run.status !== 0) problems.push(`[${name}]\n${(run.stdout + run.stderr).trim()}`);
}
if (problems.length === 0) {
  // Silence would read as "clean". The Stop gate still runs the full lint.
  if (unfinished.length > 0) {
    console.log(JSON.stringify({ systemMessage: `lint-on-edit: ${unfinished.join(", ")} did not finish on ${relative(root, file)} - NOT verified` }));
  }
  process.exit(0);
}
process.stderr.write(
  `Lint found problems in the file just written:\n${problems.join("\n")}\n` +
    "Fix them now (`npm run lint:fix` handles most); do not add a blanket suppression to get past this.\n",
);
process.exit(2);
