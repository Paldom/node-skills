#!/usr/bin/env node
// Stop hook: refuse to end the turn while the project's own gate is red.
// Runs the package.json scripts that exist among SCRIPTS, in order. Exit 2 means
// "keep working". On the retry round (stop_hook_active) it re-checks once and then
// releases with a visible NOT-verified message instead of looping; CI stays the
// authority. Node built-ins only.
import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, realpathSync } from "node:fs";
import { join, relative } from "node:path";

const SCRIPTS = ["lint", "typecheck"]; // add "lint:project" or a fast test script if they are quick
const BUDGET_MS = 200_000; // whole hook; keep the settings.json timeout above this
const TAIL = 30;

let payload = {};
try {
  payload = JSON.parse(readFileSync(0, "utf8"));
} catch {
  process.exit(0);
}
const projectDir = process.env.CLAUDE_PROJECT_DIR || process.cwd();

// CLAUDE_PROJECT_DIR stays on the starting checkout when the agent moves into a git
// worktree; the event's cwd follows it. Verify that worktree (same subdirectory) when
// it belongs to this repository, otherwise the project dir.
function activeRoot() {
  const git = (cwd, arg) => {
    const r = spawnSync("git", ["-C", cwd, "rev-parse", "--path-format=absolute", arg], { encoding: "utf8", timeout: 10_000 });
    return r.status === 0 ? r.stdout.trim() : "";
  };
  const cwd = payload.cwd;
  if (typeof cwd !== "string" || !existsSync(cwd)) return projectDir;
  const common = git(projectDir, "--git-common-dir");
  const here = git(projectDir, "--show-toplevel");
  const there = git(cwd, "--show-toplevel");
  if (!common || !here || !there || common !== git(cwd, "--git-common-dir") || here === there) return projectDir;
  return join(there, relative(realpathSync(here), realpathSync(projectDir)));
}
const root = activeRoot();
const pkgPath = join(root, "package.json");
if (!existsSync(pkgPath)) process.exit(0);

const release = (message) => {
  // On exit 0 stderr only reaches the debug log; systemMessage is what the user sees.
  console.log(JSON.stringify({ systemMessage: message }));
  process.exit(0);
};

let scripts = {};
try {
  scripts = JSON.parse(readFileSync(pkgPath, "utf8")).scripts ?? {};
} catch {
  release("stop-verify: package.json is not valid JSON - NOT verified");
}
const runner = existsSync(join(root, "pnpm-lock.yaml")) ? "pnpm" : existsSync(join(root, "yarn.lock")) ? "yarn" : "npm";
const deadline = Date.now() + BUDGET_MS;

for (const name of SCRIPTS.filter((s) => s in scripts)) {
  const remaining = deadline - Date.now();
  const run = remaining > 0
    ? spawnSync(runner, ["run", name], { cwd: root, encoding: "utf8", timeout: remaining, maxBuffer: 64 * 1024 * 1024, env: { ...process.env, NO_COLOR: "1", FORCE_COLOR: "0" } })
    : { error: new Error("budget exhausted") };
  if (run.error || run.status === null) {
    release(`stop-verify: could not finish \`${runner} run ${name}\` (${run.error?.message ?? "timeout"}) - NOT verified`);
  }
  if (run.status !== 0) {
    const tail = (run.stdout + run.stderr).trim().split("\n").slice(-TAIL).join("\n");
    if (payload.stop_hook_active) {
      release(`stop-verify: \`${runner} run ${name}\` is still red after a fix round - releasing. NOT verified:\n${tail}`);
    }
    process.stderr.write(`\`${runner} run ${name}\` is red - fix it before finishing:\n${tail}\n`);
    process.exit(2);
  }
}
process.exit(0);
