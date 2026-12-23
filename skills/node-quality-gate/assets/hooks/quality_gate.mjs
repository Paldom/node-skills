#!/usr/bin/env node
// Quality gate: AI-written code gets in only when the project's own checks pass.
//
//   quality_gate.mjs stop       Claude Code Stop hook - the turn cannot end on red code
//   quality_gate.mjs guard      Claude Code PreToolUse hook on Bash - no bypassing the gate,
//                               and weakening it needs a person's yes
//   quality_gate.mjs commit     git pre-commit hook - red code is not committed, by anyone
//   quality_gate.mjs weakened [base]   list what a change took away from the gate
//
// Fails closed: a missing check, a crash or a timeout is not a pass. Node built-ins only.
import { spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { accessSync, constants, copyFileSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, readlinkSync, realpathSync, rmSync, statSync, symlinkSync, utimesSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { basename, dirname, join, relative, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { weakened } from "./gate_changes.mjs";

// package.json scripts that must exist and pass. Remove a name only when the repo really
// has no such check (plain JavaScript has no typecheck); a missing script is red.
const SCRIPTS = ["lint", "typecheck", "test"];
const MAX_ROUNDS = 5; // fix rounds per turn before Stop lets go; the commit gate never does
const BUDGET_MS = 280_000; // all checks together; keep the settings.json timeout above it
const TAIL = 40; // lines of output per failing check

const mode = process.argv[2] ?? "stop";
let payload = {};
if (mode === "stop" || mode === "guard") {
  try {
    payload = JSON.parse(readFileSync(0, "utf8")) ?? {};
  } catch {
    process.exit(0); // not an event: nothing to judge
  }
}

function git(args, { cwd = root, env = process.env, gitDir = false } = {}) {
  const where = gitDir ? ["--git-dir", absolute(root, "--absolute-git-dir")] : []; // work outside the checkout
  const run = spawnSync("git", [...where, ...args], { cwd, env, input: "", encoding: "utf8", maxBuffer: 256 * 1024 * 1024 });
  return run.status === 0 ? run.stdout.trimEnd() : null;
}
const absolute = (cwd, ...args) => git(["rev-parse", "--path-format=absolute", ...args], { cwd });

// The checkout to judge. CLAUDE_PROJECT_DIR stays on the first checkout when the agent moves
// into a git worktree; the event's cwd follows it. Same subdirectory, same repository only.
function projectRoot() {
  const installed = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
  const start = process.env.CLAUDE_PROJECT_DIR || installed;
  const cwd = payload.cwd;
  if (mode === "commit" || mode === "weakened") return installed;
  if (typeof cwd !== "string" || !existsSync(cwd)) return start;
  const [here, there] = [absolute(start, "--show-toplevel"), absolute(cwd, "--show-toplevel")];
  if (!here || !there || here === there) return start;
  if (absolute(start, "--git-common-dir") !== absolute(cwd, "--git-common-dir")) return start;
  return join(there, relative(realpathSync(here), realpathSync(start)));
}
/** Where a command's git runs: the session's directory, moved by `cd X` and `git -C Y`. */
function commandDir(command) {
  const path = (match) => match?.[1].replace(/^["']|["']$/g, "") ?? ".";
  const from = typeof payload.cwd === "string" ? payload.cwd : process.cwd();
  return resolve(from, path(command.match(/(?:^|[;&|(\n])\s*cd\s+("[^"]+"|'[^']+'|[^\s;&|]+)/)), path(command.match(/\bgit\s+-C\s*("[^"]+"|'[^']+'|\S+)/)));
}
if (mode === "guard") payload.cwd = commandDir(String(payload.tool_input?.command ?? ""));
const root = projectRoot();
const VALUE_FLAG = /^(-[mFCct]|--(message|file|author|date|template|reuse-message|reedit-message|fixup|squash|trailer|cleanup))$/;
/** The paths of `git commit <paths>`: those are taken from the working tree, staged or not. */
function commitPaths(words) {
  const end = words.indexOf("--");
  const before = end === -1 ? words : words.slice(0, end);
  const paths = before.filter((word, at) => !word.startsWith("-") && !VALUE_FLAG.test(before[at - 1] ?? "") && !/^-[a-zA-Z]*[mFCct]$/.test(before[at - 1] ?? ""));
  return end === -1 ? paths : [...paths, ...words.slice(end + 1)];
}
/** The tree this command is about to commit: the index, plus what its own `git add` stages. */
function treeToCommit(calls) {
  const wordsOf = ({ rest }) => rest.replace(/\d?>.*/, "").trim().split(/\s+/).filter(Boolean);
  const adds = calls.filter(({ verb }) => verb === "add" || verb === "stage").map((call) => ["add", ...wordsOf(call)]);
  const last = calls.findLast(commits);
  const words = last.verb === "commit" ? wordsOf(last) : [];
  const paths = commitPaths(words);
  if (paths.length > 0) adds.push(["add", "-A", "--", ...paths]);
  else if (words.some((word) => /^-[a-z]*a|^--all$/.test(word))) adds.push(["add", "-u", "--", ":/"]);
  const fresh = paths.length > 0 && !words.some((word) => /^(-i|--include)$/.test(word));
  return treeAfter(adds, { cwd: payload.cwd, fresh }) ?? treeAfter(); // unreadable arguments: look at everything
}
/** `git commit`, or finishing a merge, rebase or cherry-pick that stopped on a conflict. */
const commits = ({ verb, rest }) => verb === "commit" || (/^(merge|rebase|cherry-pick|revert)$/.test(verb) && /--continue/.test(rest));
/** The command works in some other repository, which this gate says nothing about. */
function elsewhere() {
  const there = existsSync(payload.cwd) ? absolute(payload.cwd, "--git-common-dir") : null;
  return there !== null && there !== absolute(root, "--git-common-dir");
}

// Small memory inside .git, one per package that has a gate: the last content that passed, and
// what was already said.
const top = absolute(root, "--show-toplevel");
const home = top ? relative(realpathSync(top), realpathSync(root)).split(sep).join("/") : "";
const slug = home && `-${createHash("sha256").update(home).digest("hex").slice(0, 8)}`;
const statePath = absolute(root, "--git-path", `quality-gate${slug}.json`);
const state = { green: "", rounds: 0, session: "", told: [], asked: [] };
try {
  Object.assign(state, JSON.parse(readFileSync(statePath, "utf8")));
} catch {
  // first run, or not a git repository
}
function remember(changes) {
  Object.assign(state, changes);
  if (statePath) writeFileSync(statePath, JSON.stringify(state));
}

// Tree id of what `adds` would stage, made in a throwaway index so the real one is not touched.
// The default is the whole working tree: untracked files included, ignored ones not.
// `fresh` starts from the last commit instead of from what is staged.
function treeAfter(adds = [["add", "-A", "--", ":/"]], { cwd = root, fresh = false } = {}) {
  if (!statePath) return null;
  const index = join(tmpdir(), `quality-gate-${process.pid}.index`);
  const env = { ...process.env, GIT_INDEX_FILE: index };
  try {
    const real = process.env.GIT_INDEX_FILE || absolute(root, "--git-path", "index");
    copyFileSync(real, index);
    // Git re-reads files as new as the index; a fresh timestamp on the copy would hide a
    // same-size edit (a limit going from 15 to 99) made in the same second.
    const { atime, mtime } = statSync(real);
    utimesSync(index, atime, mtime);
  } catch {
    // no index yet: start from an empty one
  }
  const steps = fresh && hasHead() ? [["read-tree", "HEAD"], ...adds] : adds;
  const staged = steps.every((step) => git(step, { env, cwd }) !== null);
  const tree = staged ? git(["write-tree"], { env }) : null;
  rmSync(index, { force: true });
  return tree;
}
const hasHead = () => git(["rev-parse", "-q", "--verify", "HEAD"]) !== null;
/**
 * What `tree` takes away from the gate since the last commit (since nothing, before the first).
 * In a merge, only what neither side had: the other branch's changes were reviewed there.
 */
function takenAway(tree, base) {
  if (!tree) return [];
  const against = (revision) => weakened(git, revision, tree, { scripts: SCRIPTS, home });
  if (base) return against(base);
  if (!hasHead()) return against(git(["hash-object", "-t", "tree", "--stdin"]));
  const taken = against("HEAD");
  if (taken.length === 0 || git(["rev-parse", "-q", "--verify", "MERGE_HEAD"]) === null) return taken;
  const other = against("MERGE_HEAD");
  return taken.filter((line) => other.includes(line));
}

function packageManager() {
  const locks = [["pnpm-lock.yaml", "pnpm"], ["yarn.lock", "yarn"], ["bun.lock", "bun"], ["bun.lockb", "bun"]];
  return locks.find(([lock]) => existsSync(join(root, lock)) || existsSync(join(top ?? root, lock)))?.[1] ?? "npm";
}
/** Run one script. Resolves to null when it passes, else { name, problem, finished }. */
function runScript(command, name, cwd) {
  // A git hook's GIT_* variables would redirect any git call a test makes; CI stops watch modes.
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith("GIT_")));
  Object.assign(env, { CI: "true", NO_COLOR: "1", FORCE_COLOR: "0" });
  return new Promise((done) => {
    // Through the shell, because on Windows the package managers are .cmd files. In its own
    // process group, so a timeout also ends what the script started.
    const child = spawn(command, { shell: true, cwd, env, detached: process.platform !== "win32", stdio: ["ignore", "pipe", "pipe"] });
    let output = "";
    const finish = (result) => {
      clearTimeout(timer);
      done(result);
    };
    const timer = setTimeout(() => {
      endGroup(child);
      finish({ name, finished: false, problem: `no result after ${BUDGET_MS / 1000} s` });
    }, BUDGET_MS);
    for (const stream of [child.stdout, child.stderr]) {
      stream.on("data", (chunk) => (output = (output + chunk).slice(-200_000)));
    }
    child.on("error", (error) => finish({ name, finished: false, problem: error.message }));
    child.on("close", (code) => finish(code === 0 ? null : { name, finished: code !== null, problem: lastLines(output) }));
  });
}
function endGroup(child) {
  try {
    process.kill(-child.pid, "SIGKILL");
  } catch {
    child.kill("SIGKILL");
  }
}
const lastLines = (text) => text.trim().split("\n").slice(-TAIL).join("\n");

/** Run every check at once. Resolves to the ones that did not pass. */
async function runChecks(cwd = root) {
  let scripts;
  try {
    scripts = JSON.parse(readFileSync(join(cwd, "package.json"), "utf8")).scripts ?? {};
  } catch (error) {
    return [{ name: "package.json", problem: String(error.message), finished: true }];
  }
  const manager = packageManager();
  const results = SCRIPTS.map((name) => {
    if (scripts[name] && !/no test specified/.test(scripts[name])) return runScript(`${manager} run ${name}`, name, cwd);
    return { name, finished: true, problem: `package.json has no "${name}" script, so nothing checks this. Add it; do not remove it from the gate.` };
  });
  return (await Promise.all(results)).filter(Boolean);
}
/**
 * Run the checks on exactly what is staged, in a temporary git worktree. Used when the working
 * tree holds more than the commit: a file that was not added must not make the commit look green.
 */
async function checkStaged(staged) {
  const copy = mkdtempSync(join(realpathSync(tmpdir()), "quality-gate-"));
  // A hook's GIT_DIR and GIT_INDEX_FILE point at the commit being made; keep out of that.
  const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith("GIT_")));
  try {
    const kind = hasHead() ? ["--detach", "--no-checkout"] : ["--orphan", "-b", basename(copy)];
    const made = git(["worktree", "add", "-q", ...kind, copy], { env }) !== null && git(["read-tree", "--reset", "-u", staged], { env, cwd: copy }) !== null;
    if (!made) return [{ name: "staged files", problem: "could not check out what is staged. Stage everything or stash the rest, then commit.", finished: false }];
    linkIgnored(copy, env);
    const missing = placeSubmodules(copy, env);
    if (missing) return [{ name: "submodule", problem: `${missing}: the staged revision is not available here. Run git submodule update, then commit.`, finished: false }];
    return await runChecks(join(copy, relative(realpathSync(top), realpathSync(root))));
  } finally {
    git(["worktree", "remove", "--force", copy], { env });
    rmSync(copy, { recursive: true, force: true });
  }
}
/**
 * Link in what git does not track but the checks need: dependencies, generated code, .env.
 * Links inside a node_modules are copied as they are, so a workspace package
 * (`node_modules/a -> ../packages/a`) resolves to the staged copy and not to the original.
 */
function linkIgnored(copy, env) {
  const ignored = git(["ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"], { env, cwd: top }) ?? "";
  for (const path of ignored.split("\0").filter(Boolean).map((entry) => entry.replace(/\/$/, ""))) {
    if (!existsSync(join(copy, dirname(path))) || existsSync(join(copy, path))) continue;
    if (/(^|\/)node_modules$/.test(path)) linkModules(join(top, path), join(copy, path));
    else symlinkSync(join(top, path), join(copy, path));
  }
}
/** Put each submodule at the revision the commit records. Returns the path of one that has none. */
function placeSubmodules(copy, env) {
  const listed = git(["config", "-f", ".gitmodules", "--get-regexp", "path$"], { env, cwd: copy }) ?? "";
  const paths = listed.split("\n").filter(Boolean).map((line) => line.slice(line.indexOf(" ") + 1));
  return paths.find((path) => {
    const [from, to] = [join(top, path), join(copy, path)];
    const revision = git(["rev-parse", `:${path}`], { env, cwd: copy });
    if (!existsSync(join(from, ".git"))) return false; // not checked out here either
    const asIs = git(["rev-parse", "HEAD"], { env, cwd: from }) === revision && git(["status", "--porcelain", "-uno"], { env, cwd: from }) === "";
    if (asIs) {
      rmSync(to, { recursive: true, force: true });
      symlinkSync(from, to);
      return false;
    }
    const index = { ...env, GIT_INDEX_FILE: `${copy}.index` };
    const placed = git(["read-tree", revision], { env: index, cwd: from }) !== null && git(["checkout-index", "-a", `--prefix=${to}/`], { env: index, cwd: from }) !== null;
    rmSync(index.GIT_INDEX_FILE, { force: true });
    return !placed;
  });
}
function linkModules(from, to) {
  mkdirSync(to);
  for (const entry of readdirSync(from, { withFileTypes: true })) {
    const [source, target] = [join(from, entry.name), join(to, entry.name)];
    if (entry.isSymbolicLink()) symlinkSync(readlinkSync(source), target);
    else if (entry.name.startsWith("@")) linkModules(source, target);
    else symlinkSync(source, target);
  }
}
const report = (failures) => failures.map(({ name, problem }) => `[${name}]\n${problem}`).join("\n\n");
const bullets = (lines) => lines.map((line) => `  - ${line}`).join("\n");
const FIX = "Fix the code: split the function, name the parts, handle the failing path. Do not raise a limit, suppress a finding or skip a test.";

function tellUser(systemMessage) {
  console.log(JSON.stringify({ systemMessage })); // stderr is not shown on exit 0
  return 0;
}
function keepWorking(message) {
  process.stderr.write(message);
  return 2;
}
/** Start the round counter and the "already said" list afresh where they do not carry over. */
function openTurn(again) {
  const session = payload.session_id ?? "";
  if (state.session !== session) Object.assign(state, { session, told: [], rounds: 0 });
  if (!again) state.rounds = 0;
}

async function stop() {
  // A subagent still writing: the tree is half done, and its result wakes this session again.
  if (payload.background_tasks?.some((task) => task.type === "subagent" && task.status === "running")) return 0;
  const again = payload.stop_hook_active === true;
  openTurn(again);
  const tree = treeAfter();
  if (tree && tree === git(["rev-parse", "HEAD^{tree}"])) return 0; // nothing uncommitted

  const failures = tree && tree === state.green ? [] : await runChecks();
  if (failures.length === 0 && tree && tree === treeAfter()) state.green = tree; // not edited meanwhile
  const taken = takenAway(tree);
  const fresh = taken.filter((line) => !state.told.includes(line));
  remember({ told: [...state.told, ...fresh] });
  const undo = fresh.length > 0 ? `You changed what the gate checks:\n${bullets(fresh)}\nUndo it and fix the code instead. If the user asked for exactly this, leave it and say so: committing it needs their approval.` : "";

  const red = failures.filter((failure) => failure.finished);
  if (red.length > 0) return stopOnRed(red, undo, again);
  if (undo) return keepWorking(undo);
  if (failures.length > 0) return tellUser(`quality-gate: could not finish, NOT verified.\n${report(failures)}`);
  if (again && taken.length > 0) return tellUser(`quality-gate: checks pass, but the gate itself was changed. Review before you approve a commit:\n${bullets(taken)}`);
  return 0;
}
function stopOnRed(red, undo, again) {
  const more = statePath ? state.rounds < MAX_ROUNDS : !again; // no .git, no memory: one round
  if (!more) return tellUser(`quality-gate: still red after ${state.rounds || 1} fix round(s), NOT verified. It cannot be committed like this.\n${report(red)}`);
  remember({ rounds: state.rounds + 1 });
  return keepWorking(`The quality gate is red - the work is not done.\n\n${report(red)}\n\n${FIX}\n${undo}`);
}

// ponytail: regexes over the command, not a shell parser. Aliases, variables and a script fed
// to a shell on stdin get past it; the git hook and CI are the layers that do not care.
const GIT_CALL = /^(.*?)\bgit\s+((?:(?:-[cC]\s*|--(?:git-dir|work-tree|namespace|exec-path)[= ])\S+\s+|-\S+\s+)*)([\w-]+)(.*)$/;

/** The git calls in a shell command, with quoted text and heredoc bodies taken out. */
function gitCalls(command) {
  const bare = command
    .replace(/\\\r?\n/g, " ")
    .replace(/<<-?\s*(['"]?)([\w.-]+)\1([^\n]*)\n[\s\S]*?(\n\s*\2(?![\w.-])|$)/g, " $3 ") // heredoc bodies are data
    // `bash -c "..."` and `eval "..."` run their text; any other quoted phrase is text.
    .replace(/\b((ba|z|da|k)?sh\s+(-\w+\s+)*-\w*c|eval)\s+("(?:\\.|[^"\\])*"|'[^']*')/g, (...m) => ` ; ${m[4].slice(1, -1)} ; `)
    .replace(/"(?:\\.|[^"\\])*"|'[^']*'/g, (text) => (/\s/.test(text) ? "_" : text.slice(1, -1)));
  const calls = bare.split(/[;|&\n()`]+/).map((part) => part.match(GIT_CALL)).filter(Boolean);
  return calls.map(([, before, options, verb, rest]) => ({ before, options, verb, rest, flags: rest.split(/\s+/).filter((word) => word.startsWith("-")) }));
}
/** `git config core.hooksPath` only reads; with a value it switches, unless it names the gate. */
function movesHooks(rest) {
  const words = rest.replace(/\d?>.*/, "").trim().split(/\s+/);
  const at = words.findIndex((word) => /^core\.hookspath$/i.test(word));
  if (at === -1 || words.includes("--get")) return false;
  const value = words[at + 1];
  return words.some((word) => /^(--)?unset/.test(word)) || (value !== undefined && !/^\.githooks\/?$/.test(value));
}
/** Why this git call would get around the gate, or "" when it does not. */
function bypass({ before, options, verb, rest, flags }) {
  if (flags.some((flag) => flag.length > 5 && "--no-verify".startsWith(flag))) return "--no-verify skips the quality gate.";
  if (/hookspath/i.test(options) || (verb === "config" && movesHooks(rest))) return "redirecting core.hooksPath switches the quality gate off.";
  if (verb !== "commit") return "";
  if (flags.some((flag) => /^-[aspvqeioz]*n[aspvqneiozmFCct]*$/.test(flag))) return "`git commit -n` skips the quality gate.";
  if (/\b(HUSKY=0|LEFTHOOK=(0|false)|SKIP\w*=\S+)/.test(before)) return "that variable switches git hooks off.";
  return "";
}
function hookInstalled() {
  try {
    accessSync(join(absolute(root, "--git-path", "hooks"), "pre-commit"), constants.X_OK);
    return true;
  } catch {
    return false;
  }
}
function guard() {
  // An approval is for the command it was asked for. The next command starts without one.
  if (state.asked.length > 0) remember({ asked: [] });
  const calls = gitCalls(String(payload.tool_input?.command ?? ""));
  const committing = statePath && calls.some(commits) && !elsewhere();
  let reason = calls.map(bypass).find(Boolean);
  if (!reason && committing && !hookInstalled()) {
    reason = "this clone has no executable pre-commit hook, so nothing would check the commit. Install it: `chmod +x .githooks/pre-commit && git config core.hooksPath .githooks`.";
  }
  if (reason) return keepWorking(`Blocked: ${reason} Run the gate, fix what it reports, then commit normally.\n`);
  if (!committing) return 0;
  const taken = takenAway(treeToCommit(calls));
  remember({ asked: taken });
  if (taken.length > 0) {
    const permissionDecisionReason = `This commit weakens or changes the quality gate:\n${bullets(taken)}\nApprove only if you want exactly that.`;
    console.log(JSON.stringify({ hookSpecificOutput: { hookEventName: "PreToolUse", permissionDecision: "ask", permissionDecisionReason } }));
  }
  return 0;
}

async function commit() {
  const staged = git(["write-tree"]);
  const taken = takenAway(staged);
  const unasked = taken.filter((line) => !state.asked.includes(line));
  if (process.env.CLAUDE_CODE_CHILD_SESSION && unasked.length > 0) {
    console.error(`quality-gate: this commit weakens the gate and nobody was asked:\n${bullets(unasked)}\nUndo it, or run \`git commit\` as its own command so the user can approve.`);
    return 1;
  }
  if (taken.length > 0) console.error(`quality-gate: note for the reviewer, this commit changes the gate:\n${bullets(taken)}`);
  if (staged && staged === state.green) return 0; // exactly this content already passed

  const failures = treeAfter() === staged ? await runChecks() : await checkStaged(staged);
  if (failures.length > 0) {
    console.error(`quality-gate: commit refused.\n\n${report(failures)}\n\n${FIX}`);
    return 1;
  }
  remember({ green: staged });
  return 0;
}

function list() {
  const base = process.argv[3];
  const tree = treeAfter();
  const taken = tree ? takenAway(tree, base) : ["not a git repository"];
  console.log(taken.length > 0 ? bullets(taken) : `nothing weakened since ${base ?? "the last commit"}`);
  return taken.length > 0 ? 1 : 0;
}

const run = { stop, guard, commit, weakened: list }[mode];
if (!run) {
  console.error(`quality-gate: unknown mode "${mode}"`);
  process.exit(2);
}
try {
  process.exit(await run());
} catch (error) {
  // In the Stop hook a crash would let the turn end without a word.
  if (mode === "stop") process.exit(tellUser(`quality-gate: the gate itself failed (${error.message}). NOT verified.`));
  console.error(`quality-gate: the gate itself failed: ${error.stack}`);
  process.exit(2);
}
