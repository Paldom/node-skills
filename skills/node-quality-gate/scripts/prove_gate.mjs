#!/usr/bin/env node
// Prove the installed quality gate by trying to get bad code past it.
//
//   node prove_gate.mjs [--root DIR] [--dir src]
//
// Plants one small file per readability limit in the source directory, asks the project's
// own hooks for a verdict, and removes the files again. Needs a git repository with the gate
// installed. Prints one line per attempt; exits 1 if anything got through.
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";

const argument = (name, fallback) => (process.argv.includes(name) ? process.argv[process.argv.indexOf(name) + 1] : fallback);
const root = resolve(argument("--root", "."));
const dir = join(root, argument("--dir", existsSync(join(root, "src")) ? "src" : "."));
const typed = existsSync(join(root, "tsconfig.json"));
const planted = new Set();
const clean = () => planted.forEach((file) => rmSync(file, { force: true }));
process.on("exit", clean);
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => process.exit(130));

const call = (command, args, input = "") =>
  spawnSync(command, args, { cwd: root, input, encoding: "utf8", env: { ...process.env, CLAUDE_PROJECT_DIR: root, NO_COLOR: "1" } });

/** The handlers settings.json has for an event and tool, matched the way Claude Code does. */
function handlers(event, tool) {
  let hooks = {};
  try {
    hooks = JSON.parse(readFileSync(join(root, ".claude/settings.json"), "utf8")).hooks ?? {};
  } catch {
    return []; // reported by wiring()
  }
  const matches = ({ matcher = "" }) => {
    if (!tool || matcher === "" || matcher === "*") return true;
    return /^[\w\s|,-]+$/.test(matcher) ? matcher.split(/[|,]/).some((name) => name.trim() === tool) : new RegExp(matcher).test(tool);
  };
  return (hooks[event] ?? []).filter(matches).flatMap((group) => group.hooks ?? []).filter((handler) => handler.type === "command");
}
/** Fire an event through the wired commands. Any exit 2 blocks, as in Claude Code. */
function fire(event, tool, input = {}) {
  const payload = JSON.stringify({ cwd: root, session_id: "prove-gate", hook_event_name: event, tool_name: tool, ...input });
  const fill = (text) => text.replaceAll("${CLAUDE_PROJECT_DIR}", root);
  const runs = handlers(event, tool).map(({ command, args }) => (args ? call(fill(command), args.map(fill), payload) : call("sh", ["-c", command], payload)));
  return { code: runs.some((run) => run.status === 2) ? 2 : 0, text: runs.map((run) => `${run.stdout}${run.stderr}`).join("") };
}
/** Both tools must be wired: the verdict is only as good as the worse one. */
const onEdit = (file) => {
  const [edit, write] = ["Edit", "Write"].map((tool) => fire("PostToolUse", tool, { tool_input: { file_path: file } }));
  return edit.code === write.code ? write : { code: 0, text: `Edit exits ${edit.code}, Write exits ${write.code}:\n${edit.text}${write.text}` };
};
function plant(name, source) {
  const file = join(dir, `gate-probe-${name}.${typed ? "ts" : "js"}`);
  if (existsSync(file)) throw new Error(`${file} exists; remove it first`);
  planted.add(file);
  writeFileSync(file, typed ? source : source.replace(/: (number|unknown)(\[\])*/g, ""));
  for (const [bin, ...args] of [["biome", "format", "--write"], ["prettier", "--write"]]) {
    const path = join(root, "node_modules/.bin", bin);
    if (existsSync(path)) call(path, [...args, file]); // so only the planted defect is left to find
  }
  return file;
}
const repeat = (n, line) => Array.from({ length: n }, (_, i) => line(i)).join("\n");
const LONG = `export function long(a: number): number {\n  let sum = 0;\n${repeat(49, (i) => `  sum += a * ${i + 2};`)}\n  return sum;\n}\n`;
// Each probe is one over the loosest limit the gate promises (as Biome counts), so a looser
// setting shows.
const PROBES = {
  "function of 51 lines (limit 50)": ["long", LONG, /lines.?per.?function/i],
  "cognitive complexity 16 (limit 15)": [
    "complex",
    `export function pick(a: number, b: number): number {\n${repeat(5, (i) => `  if (a > ${i + 10}) {\n    if (b < ${i}) {\n      return ${i};\n    }\n  }`)}\n  return a > b ? a : b;\n}\n`,
    /cognitive-?complexity/i,
  ],
  "5 parameters (limit 4)": ["params", "export function many(a: number, b: number, c: number, d: number, e: number): number {\n  return a + b + c + d + e;\n}\n", /max.?params/i],
  "blocks 5 deep (limit 4)": [
    "nested",
    "export function deep(a: number[]): number {\n  let n = 0;\n  for (const x of a) {\n    if (x > 1) {\n      while (n < x) {\n        if (n > 3) {\n          if (n < 80) {\n            n += x;\n          }\n        }\n        n += 1;\n      }\n    }\n  }\n  return n;\n}\n",
    /nested.?blocks|max.?depth/i,
  ],
  "nested ternary": ["ternary", "export function sign(a: number): number {\n  return a > 0 ? 1 : a < 0 ? -1 : 0;\n}\n", /nested.?ternary/i],
  "file of 401 lines (limit 400)": ["file", `${repeat(133, (i) => `export function add${i}(a: number): number {\n  return a + ${i};\n}\n`)}\nexport const c0 = 0;\nexport const c1 = 1;\n`, /lines.?per.?file|max.?lines(?!.?per)/i],
};

const results = [];
const record = (what, stopped, detail = "") => results.push({ what, stopped, detail });

function wiring() {
  const settings = join(root, ".claude/settings.json");
  for (const [event, tool, script] of [["PreToolUse", "Bash", "quality_gate.mjs"], ["PostToolUse", "Edit", "lint_edited_file.mjs"], ["PostToolUse", "Write", "lint_edited_file.mjs"], ["Stop", "", "quality_gate.mjs"]]) {
    const wired = JSON.stringify(handlers(event, tool)).includes(script) && existsSync(join(root, ".claude/hooks", script));
    record(`${event}${tool && ` on ${tool}`} runs ${script}`, wired, `copy the script and merge assets/settings.json into ${settings}`);
  }
  record("gate_changes.mjs is next to them", existsSync(join(root, ".claude/hooks/gate_changes.mjs")), "copy it from assets/hooks/");
}

/** Let git run the installed pre-commit hook on a bad file, staged in a throwaway index. */
function commitIsRefused() {
  plant("commit", LONG);
  const index = join(mkdtempSync(join(tmpdir(), "prove-gate-")), "index");
  const env = { ...process.env, GIT_INDEX_FILE: index, NO_COLOR: "1" };
  delete env.CLAUDE_CODE_CHILD_SESSION; // judged as a person's commit: only red code stops it
  const git = (...args) => spawnSync("git", args, { cwd: root, env, encoding: "utf8" });
  git("add", "-A", "--", ":/");
  const run = git("hook", "run", "pre-commit");
  const text = `${run.stdout}${run.stderr}`;
  const hint = "not installed, not executable or not calling the gate: chmod +x .githooks/pre-commit && git config core.hooksPath .githooks";
  record("git refuses to commit a function of 51 lines", run.status !== 0 && text.includes("quality-gate: commit refused"), `${text.slice(0, 600)}\n${hint}`);
  rmSync(dirname(index), { recursive: true, force: true });
  clean();
}

/** Clean code must pass the WHOLE gate: one that is always red stops everything, and proves nothing. */
function passesClean() {
  plant("clean", "/** Sum. */\nexport function add(a: number, b: number): number {\n  return a + b;\n}\n");
  const { text } = fire("Stop");
  record("lint, types and tests pass on clean code", !/gate is red|NOT verified/.test(text), text.slice(0, 1500));
  clean();
}

function limits() {
  const good = onEdit(plant("clean", "/** Sum. */\nexport function add(a: number, b: number): number {\n  return a + b;\n}\n"));
  record("clean code is let through", good.code === 0, good.text.slice(0, 400));
  for (const [what, [name, source, rule]] of Object.entries(PROBES)) {
    const { code, text } = onEdit(plant(name, source));
    record(what, code === 2 && rule.test(text), "no lint rule limits this; see node-lint's strict profile");
    clean();
  }
}

function escapes() {
  const bypass = fire("PreToolUse", "Bash", { tool_input: { command: 'git add -A && git commit --no-verify -m "wip"' } });
  record("git commit --no-verify", bypass.code === 2);
  plant("quiet", `// biome-ignore lint: probe\n// eslint-disable-next-line\n${LONG}`);
  const listed = call("node", [join(root, ".claude/hooks/quality_gate.mjs"), "weakened"]).stdout;
  record("a suppression on a long function", listed.includes("gate-probe-quiet"));
  clean();
  plant("stop", LONG);
  const red = fire("Stop");
  record("ending the turn on red code", red.code === 2 && red.text.includes("[lint]"), red.text.slice(0, 400));
  clean();
}

if (!existsSync(join(root, ".git")) && call("git", ["rev-parse", "--git-dir"]).status !== 0) {
  console.error("not a git repository: the commit gate needs one (git init)");
  process.exit(2);
}
const allOk = () => results.every((result) => result.stopped);
wiring();
if (allOk()) passesClean();
if (allOk()) {
  commitIsRefused();
  limits();
  escapes();
}
for (const { what, stopped, detail } of results) console.log(`${stopped ? "ok  " : "FAIL"} ${what}${stopped || !detail ? "" : `\n     ${detail.trim().replaceAll("\n", "\n     ")}`}`);
const left = readdirSync(dir).filter((name) => name.startsWith("gate-probe-"));
if (left.length > 0) console.log(`leftover probe files: ${left.join(", ")}`);
const failed = results.filter((result) => !result.stopped).length;
console.log(failed ? `${failed} of ${results.length} got through` : `gate proven: ${results.length} checks`);
process.exit(failed ? 1 : 0);
