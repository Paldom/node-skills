// What a change takes away from the quality gate: a suppression, a raised limit, a skipped or
// deleted test, an edited hook. A person decides about those. Used by quality_gate.mjs.
import { createHash } from "node:crypto";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, posix } from "node:path";

// Files that define the gate. Any change to one is shown to a person before it is committed.
const GATE_FILE = new RegExp(
  [
    String.raw`(^|/)(biome\.jsonc?|\.?eslint(rc|ignore|\.config)[^/]*|eslint-suppressions\.json|\.oxlintrc\.jsonc?|oxlint\.config\.[^/]*)$`,
    String.raw`(^|/)(\.prettier(rc|ignore)[^/]*|prettier\.config\.[^/]*|tsconfig[^/]*\.json|knip\.[^/]*|\.dependency-cruiser[^/]*)$`,
    String.raw`(^|/)((vitest|vite|jest)\.[^/]*config\.[^/]*|(vitest|vite|jest)\.config\.[^/]*|\.nycrc[^/]*|\.c8rc[^/]*)$`,
    String.raw`(^|/)(\.claude/(settings\.json|hooks/.*)|\.githooks/.*|\.husky/.*|\.?lefthook[^/]*|\.pre-commit-config\.yaml|\.github/workflows/.*)$`,
  ].join("|"),
);
const GATE_KEYS = ["eslintConfig", "prettier", "jest", "vitest", "knip", "c8", "nyc", "lint-staged", "simple-git-hooks"];
const CODE = ["js", "jsx", "ts", "tsx", "cjs", "mjs", "cts", "mts", "vue", "svelte", "astro", "css", "scss"];
const TEST_FILE = /[._-](test|spec)\.[^/]+$|(^|\/)(tests?|__tests__)\/.*\.(c|m)?[jt]sx?$/;
// Installed skills and agent tooling: not project code, and full of examples.
const TOOLING = /(^|\/)\.(claude|agents|codex|cursor)\//;
const TEST_CASE = /^\s*(?:it|test)(?:\.\w+)*\s*\(\s*(.*)$/;
const COMMENT_ESCAPE = /biome-ignore|(eslint|oxlint|stylelint)-disable|prettier-ignore|@ts-(ignore|nocheck|expect-error)|(c8|v8|istanbul|node:coverage)\s+(ignore|disable)|NOSONAR/;
const CODE_ESCAPES = [
  /\bas\s+unknown\s+as\b/,
  /\b(describe|it|test|suite)(\.\w+)*\.(skip|skipIf|only|todo|fixme|fails|failing)\b|\b(xit|xtest|xdescribe|fit|fdescribe)\s*\(/,
];
// Options that skip a test, on the test call or on their own line. Only in test files, and not
// with a number: `{ skip: 10 }` is pagination.
const SKIP_OPTION = [
  /(^|[{,(]\s*)(skip|todo|only):(?!\s*(false\b|\d))/,
  /\b(it|test|describe|suite)\b.*\(.*[{,]\s*(skip|todo|only)\s*[,}]/,
  /\b(t|this|ctx|context)\.(skip|todo)\(/,
];

const id = (value) => createHash("sha256").update(value).digest("hex").slice(0, 7);

/**
 * One line per thing `tree` takes away compared with `base`. A line names the new content (an
 * id or the new command), so approving one version of a file does not approve the next.
 * `gate` is { scripts, home }: the gate's script names and the folder of its package.json.
 */
export function weakened(git, base, tree, gate) {
  const names = git(["diff", "--name-status", "-M", "-z", base, tree]);
  const code = CODE.map((extension) => `:(top,glob)**/*.${extension}`);
  const diff = git(["-c", "core.quotePath=false", "diff", "-M", "--unified=0", "--no-color", "--no-ext-diff", "--no-textconv", base, tree, "--", ...code]);
  if (names === null || diff === null) return ["the change could not be read (git diff failed)"];
  const read = (revision, path) => git(["show", `${revision}:${path}`]) ?? "";
  const files = changedFiles(names);
  const manifest = posix.join(gate.home, "package.json");
  const [before, after] = [base, tree].map((revision) => parse(read(revision, manifest)));
  const called = scriptFiles(before, gate).concat(scriptFiles(after, gate));
  return [
    ...files.flatMap((change) => fileFindings(change, called, (path) => id(read(tree, path)))),
    // Every manifest: the gate's `test` may run the `test` of each workspace.
    ...files.filter(isManifest).flatMap((file) => packageFindings(parse(read(base, file.before)), parse(read(tree, file.now)), file.now, gate)),
    ...(files.some(({ now }) => /(^|\/)\.gitignore$/.test(now)) ? newlyHidden(git, base, tree) : []),
    ...lineFindings(diff),
  ];
}
const isManifest = ({ status, now }) => status !== "A" && status !== "D" && /(^|\/)package\.json$/.test(now);
const parse = (text) => {
  try {
    return JSON.parse(text);
  } catch {
    return {};
  }
};
function changedFiles(names) {
  const parts = names.split("\0").filter(Boolean);
  const changes = [];
  while (parts.length > 0) {
    const [status, before] = parts.splice(0, 2);
    changes.push({ status: status[0], before, now: /^[RC]/.test(status) ? parts.shift() : before });
  }
  return changes;
}
function fileFindings({ status, before, now }, called, version) {
  const found = [];
  if ([before, now].some((path) => GATE_FILE.test(path) || called.includes(path))) {
    const verb = { A: "added", D: "deleted" }[status] ?? "changed";
    found.push(`gate file ${verb}: ${now}${status === "D" ? "" : ` (${version(now)})`}`);
  }
  if (TEST_FILE.test(before) && status === "D") found.push(`test file deleted: ${before}`);
  if (TEST_FILE.test(before) && status === "R" && !TEST_FILE.test(now)) found.push(`test file moved out of the tests: ${before} -> ${now}`);
  return found;
}
/** Linters that follow .gitignore skip these although git still tracks them. */
function newlyHidden(git, base, tree) {
  const before = hidden(git, base);
  return hidden(git, tree)
    .filter((path) => !before.includes(path))
    .map((path) => `tracked file hidden from the linters by .gitignore: ${path}`);
}
/** Tracked source files that the .gitignore files of `tree` (not of the checkout) exclude. */
function hidden(git, tree) {
  const folder = mkdtempSync(join(tmpdir(), "gate-ignore-"));
  const env = { ...process.env, GIT_INDEX_FILE: join(folder, "index"), GIT_WORK_TREE: folder };
  const run = (...args) => git(args, { env, cwd: folder, gitDir: true });
  run("read-tree", tree);
  const rules = (run("ls-files", "-z", "--", ":(top,glob)**/.gitignore") ?? "").split("\0").filter(Boolean);
  if (rules.length > 0) run("checkout-index", "-q", "--", ...rules);
  const listed = run("ls-files", "-z", "-c", "-i", "--exclude-standard") ?? "";
  rmSync(folder, { recursive: true, force: true });
  return listed.split("\0").filter((path) => CODE.includes(path.split(".").pop()));
}
function packageFindings(old, fresh, path, gate) {
  const names = new Set([...reachable(old.scripts, gate), ...reachable(fresh.scripts, gate)]);
  const changed = [...names].filter((name) => old.scripts?.[name] !== fresh.scripts?.[name]);
  const keys = GATE_KEYS.filter((key) => JSON.stringify(old[key]) !== JSON.stringify(fresh[key]));
  return [
    ...changed.map((name) => `script "${name}" is now: ${fresh.scripts?.[name] ?? "(removed)"} [${path}]`),
    ...keys.map((key) => `"${key}" changed: ${path} (${id(JSON.stringify(fresh[key]) ?? "")})`),
  ];
}
/** The gate's scripts and every script they call, each with its pre and post script. */
function reachable(scripts = {}, gate) {
  const found = new Set(["prepare", ...gate.scripts].filter((name) => name in scripts));
  const add = (name) => name in scripts && found.add(name);
  for (const name of found) {
    // A Set also visits what is added on the way.
    [`pre${name}`, `post${name}`, ...calledBy(scripts[name], Object.keys(scripts))].forEach(add);
  }
  return found;
}
const commands = (script) => script.split(/&&|\|\||[;|&()]/).map((part) => part.replace(/["']/g, "").trim().split(/\s+/));
/** Script names that a package.json command runs: `npm run a`, `pnpm a`, `run-p a "b:*"`. */
function calledBy(script, names) {
  return commands(script).flatMap((words) => {
    const at = words.findIndex((word) => /^(npm|pnpm|yarn|bun|node|npm-run-all2?|run-[sp])$/.test(word));
    if (at === -1) return [];
    const rest = words.slice(at + 1).filter((word) => !word.startsWith("-") || word === "--run");
    if (/^(npm-run-all2?|run-[sp])$/.test(words[at])) return rest.flatMap((word) => matching(word, names));
    return /^(run|run-script|--run)$/.test(rest[0]) ? rest.slice(1, 2) : rest.slice(0, 1);
  });
}
function matching(pattern, names) {
  const glob = new RegExp(`^${pattern.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*+/g, ".*")}$`);
  return names.filter((name) => glob.test(name));
}
/** Repository files that the gate's scripts name: `node scripts/lint.mjs`, `make check`. */
function scriptFiles({ scripts = {} }, gate) {
  const words = [...reachable(scripts, gate)].flatMap((name) => commands(scripts[name]).flat());
  const files = words.filter((word) => /[./]/.test(word) && !word.includes("*")).map((word) => posix.join(gate.home, word));
  return words.includes("make") ? [...files, posix.join(gate.home, "Makefile")] : files;
}
/** The added and removed lines of a diff, as { sign, file, text }. */
function changedLines(diff) {
  let file = "";
  const lines = [];
  for (const line of diff.split("\n")) {
    if (line.startsWith("+++ ")) file = line.slice(4).replace(/^"?b\//, "").replace(/["\t]+$/, "");
    else if (/^[+-](?!-- )/.test(line)) lines.push({ sign: line[0], file, text: line.slice(1).trim() });
  }
  return lines;
}
/** One line of code split into { code, comment }, strings blanked: `"// @ts-ignore"` is text. */
function split(text) {
  if (/^(\*|<!--)/.test(text)) return { code: "", comment: text };
  let comment = "";
  const code = text.replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\/\/.*|\/\*.*?(?:\*\/|$)|<!--.*/g, (part) => {
    if (/^["'`]/.test(part)) return "_";
    comment += part;
    return " ";
  });
  return { code, comment };
}
function isEscape({ file, text }) {
  if (TOOLING.test(file)) return false;
  const { code, comment } = split(text);
  const skips = TEST_FILE.test(file) ? SKIP_OPTION : [];
  return COMMENT_ESCAPE.test(comment) || [...CODE_ESCAPES, ...skips].some((escape) => escape.test(code));
}
function lineFindings(diff) {
  const lines = changedLines(diff);
  const escapes = lines.filter(isEscape);
  const removed = escapes.filter((line) => line.sign === "-").map((line) => line.text);
  const found = [];
  for (const { file, text } of escapes.filter((line) => line.sign === "+" && !GATE_FILE.test(line.file))) {
    const moved = removed.indexOf(text); // the same line removed elsewhere: moved, not new
    if (moved === -1) found.push(`suppression added: ${file}: ${text.slice(0, 160)}`);
    else removed.splice(moved, 1);
  }
  return [...found, ...lostTests(diff)];
}
/** Tests that are gone by title. One that only got another title is still there. */
function lostTests(diff) {
  const title = (line) => TEST_CASE.exec(line.slice(1))?.[1].match(/^(["'`])(.*?)\1/)?.[2];
  const gone = new Set();
  const there = new Set();
  for (const hunk of diff.split(/^(?=@@ |diff --git )/m)) {
    const changed = hunk.split("\n").filter((line) => /^[+-](?!-- |\+\+ )/.test(line));
    const added = changed.filter((line) => line[0] === "+").map(title).filter(Boolean);
    const removed = changed.filter((line) => line[0] === "-").map(title).filter(Boolean);
    added.forEach((name) => there.add(name));
    const renamed = changed.length === 2 && added.length === 1;
    if (!renamed) removed.forEach((name) => gone.add(name));
  }
  return [...gone].filter((name) => !there.has(name)).map((name) => `test removed: ${name}`);
}
