---
name: node-quality-gate
description: Installs hooks that let AI-written code into a Node/TypeScript repo only when it is good - function length, complexity, lint, types and tests checked on every edit, before the agent finishes and at every commit. Use when asked to enforce code quality on Claude or any agent, to add or fix a Claude Code hook (lint-on-edit, Stop) or a pre-commit hook, or to stop messy commits, skipped checks and silenced rules. Not for picking lint rules or CI.
license: MIT
argument-hint: [install|prove|troubleshoot]
---

# node-quality-gate

Makes code quality a condition instead of advice. The failures this skill fixes: a strict
lint config that nothing enforces, a Stop hook that lets go after one try, commits that no
hook looks at, and agents that turn a red check green by suppressing the finding, raising
the limit or deleting the test.

| Moment | What runs | Bad code |
|---|---|---|
| Every edit | `lint_edited_file.mjs` on that one file | findings go back to the agent at once |
| Agent wants to finish | `quality_gate.mjs stop`: `lint`, `typecheck`, `test` | must keep working, up to 5 fix rounds, then a visible "NOT verified" |
| Any `git commit`, by any agent or person | git pre-commit hook: the same checks | refused, always |
| Agent commits a *weaker gate* (new suppression, raised limit, skipped or deleted test, edited hook) | `quality_gate.mjs guard` | the user is asked first |

## When NOT to use

- Choosing or tuning lint rules → `node-lint`. This skill enforces them.
- CI workflows and required checks → `node-ci`. Local hooks do not replace them.
- Python repositories: these hooks run package.json scripts.

## Workflow

1. **Detect.** Package manager, linter, `lint` / `typecheck` / `test` scripts, git
   repository, `.claude/settings.json`, and an existing hook manager (`.husky/`,
   `lefthook.yml`, `.pre-commit-config.yaml`, `core.hooksPath`).
2. **Make readability measurable.** The gate enforces what the linter measures, so these
   limits must be on, as errors. No linter yet, or no limits → set up `node-lint`'s strict
   profile first.

   | Limit | Biome | ESLint / Oxlint |
   |---|---|---|
   | Cognitive complexity 15 | `noExcessiveCognitiveComplexity` | `sonarjs/cognitive-complexity`; Oxlint has no such rule, run Biome next to it |
   | 50 lines per function | `noExcessiveLinesPerFunction` | `max-lines-per-function` |
   | 400 lines per file | `noExcessiveLinesPerFile` | `max-lines` |
   | 4 parameters | `useMaxParams` | `max-params` |
   | Blocks 4 deep | `nursery/noExcessiveNestedBlocks` | `max-depth` |
   | No nested ternaries | `noNestedTernary` | `no-nested-ternary` |

3. **Three scripts.** `lint` (read-only, fails on warnings and formatting), `typecheck`
   (`tsc --noEmit`), `test` (one run, no watch). A missing script is red. Only when the repo
   cannot have one - plain JavaScript has no typecheck - remove that name from `SCRIPTS` in
   `quality_gate.mjs`, and say so in the report. No tests yet → add one real test first.
4. **Install.**
   ```bash
   mkdir -p .claude/hooks .githooks && cp "${CLAUDE_SKILL_DIR}"/assets/hooks/*.mjs .claude/hooks/ && cp "${CLAUDE_SKILL_DIR}/assets/pre-commit" .githooks/pre-commit && chmod +x .githooks/pre-commit
   ```
   Then point git at the hook on every install. No `prepare` script yet:
   ```bash
   npm pkg set scripts.prepare="git config core.hooksPath .githooks || exit 0" && npm run prepare
   ```
   There is one (`npm pkg get scripts.prepare`): keep it and append
   `&& (git config core.hooksPath .githooks || exit 0)`. The `|| exit 0` is for installs
   without `.git`, such as a Docker build.
   Only when the scripts are in place: merge `assets/settings.json` into
   `.claude/settings.json`, keeping the hooks already there. The guard fails closed, so
   settings without the script block every shell command in the project. Copying refused →
   stop and give the user the commands.
   Keep the linter off `.claude/` (Biome `"!!**/.claude"`, ESLint `ignores`). A hook manager
   already in place → keep it and call the gate from it; recipes in
   `references/gate-design.md`.
5. **Existing findings.** The gate must start green. Baseline old findings, keep every limit
   (`node-lint`'s strict profile, section 8). Never raise a limit to get to green.
6. **Prove it.**
   ```bash
   node "${CLAUDE_SKILL_DIR}/scripts/prove_gate.mjs"
   ```
   It checks that clean code passes, plants code just over each limit, lets git run the real
   commit hook on it, tries `--no-verify`, a suppression and a red finish, then cleans up.
   Every line must say `ok`. A `FAIL` is a hole: fix it, run again. With Biome,
   `check_lint_setup.py --strict` from `node-lint` checks the exact settings as well.
7. **Report** the proof output, the limits in force, what was baselined, and the last mile:
   hooks are local, so the same three scripts must be a **required** check in CI (`node-ci`).
   Leave everything uncommitted unless asked; the first commit asks the user to approve the
   new gate files.

## Output spec

`prove_gate.mjs` exits 0, a clean `npm run lint && npm run typecheck && npm test`, hooks
committed-ready in `.claude/` and `.githooks/`, no limit looser than the table.

## Gotchas

- **A hook file that is not executable is ignored by git**, with only a hint on stderr. A
  file created by an editor tool is not executable; `chmod +x` it.
- **Fix the code, not the number.** Split by responsibility and name the parts. Squeezing
  statements together or extracting `part1()` / `part2()` passes the limit and reads worse.
- A finding that went quiet is not a fixed bug: `catch` and log, a cast, an optional chain.
  That is why `test` is part of the gate; cover the failing path.
- Do not weaken the gate during setup either: a `test` script of `true`, or a limit of 200.
- A person who wants a suppression approves it when the agent commits, or commits it
  themselves. The gate is there to make it a decision.
- Test suite slower than about four minutes → give `test` a fast subset and leave the full
  suite to CI (see the reference); a check that times out counts as not passed.

## Files

- `assets/hooks/quality_gate.mjs` - Stop gate, commit gate and command guard in one script;
  `gate_changes.mjs` finds what a change takes away from the gate.
- `assets/hooks/lint_edited_file.mjs` - read-only lint of the file just written.
- `assets/settings.json`, `assets/pre-commit` - the wiring.
- `scripts/prove_gate.mjs` - tries to get bad code past the installed gate.
- `references/gate-design.md` - what counts as weakening, hook managers, monorepos, other
  agents, slow suites, what the gate cannot stop, troubleshooting.
