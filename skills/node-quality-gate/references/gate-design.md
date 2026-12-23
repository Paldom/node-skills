# How the quality gate works

Checked against Claude Code's hook contract on 2026-12-22
(https://code.claude.com/docs/en/hooks) and run with Biome 2.6.11, Oxlint 1.99.0,
ESLint 10.17 and TypeScript 7.1.2. The scripts use only Node built-ins and the linters
in the project's `node_modules`.

## Contents

- [Why three layers](#why-three-layers)
- [What counts as weakening](#what-counts-as-weakening)
- [Existing hook managers](#existing-hook-managers)
- [Monorepos and worktrees](#monorepos-and-worktrees)
- [Slow suites](#slow-suites)
- [Other coding agents](#other-coding-agents)
- [What it cannot stop](#what-it-cannot-stop)
- [Rules to keep when editing the scripts](#rules-to-keep-when-editing-the-scripts)
- [Troubleshooting](#troubleshooting)

## Why three layers

The edit hook is fast and sees one file. Typed rules, tests and anything written through
the shell need the whole project, so they wait for the end of the turn. The end-of-turn
gate has to let go eventually, or an unfixable failure loops forever; the commit gate never
does. Each check is the project's own package script, so the hooks, a person and CI all run
the same thing.

Results are remembered by content in `.git/quality-gate*.json`, one file per package: a tree that already passed is
not checked twice, so a commit right after a green turn is immediate, and a turn that
changed nothing runs nothing. When the working tree holds more than the commit (a file not
added, half a file staged), the commit gate checks out what is staged into a temporary git
worktree and checks that. Ignored files (`node_modules`, `.env`, generated code) and
submodules are linked in; workspace packages resolve to the staged copy.

## What counts as weakening

Compared with `HEAD`, untracked files included:

- a suppression comment (`biome-ignore`, `eslint-disable`, `oxlint-disable`, `@ts-ignore`,
  `@ts-expect-error`, `@ts-nocheck`, coverage ignores) or `as unknown as`;
- a skipped, focused or todo test, a test that is gone by title, a test file deleted or moved
  out of the tests;
- any change to a file that defines the gate: linter, formatter, TypeScript, test-runner and
  Knip configs, `.claude/settings.json`, `.claude/hooks/`, git hooks, workflows;
- a changed `lint`, `typecheck`, `test` or `prepare` script, any script they call (with its
  `pre`/`post` scripts), a repository file they run, or config inside `package.json`;
- a `.gitignore` entry that hides a file git tracks, because linters then skip it.

A line that only moved is not reported, nor is what the other side of a merge brings along,
nor anything in installed skills (`.claude/skills/`, `.agents/`). A stricter limit is reported too: the script does
not judge direction, a person does. Each line names the new content, so approving one version
does not approve the next, and an approval is for the one command it was asked for. At the end of the turn the agent is told once to undo it;
at commit the user is asked, in every permission mode that can ask. Where nobody can answer
(`claude -p`), the commit is refused.

List it yourself, also for a whole branch:

```bash
node .claude/hooks/quality_gate.mjs weakened origin/main
```

## Existing hook managers

Keep the manager, call the gate from it, and do not set `core.hooksPath`:

- **Husky** - add `node .claude/hooks/quality_gate.mjs commit` as the last line of
  `.husky/pre-commit`.
- **Lefthook** -
  ```yaml
  pre-commit:
    commands:
      quality-gate:
        run: node .claude/hooks/quality_gate.mjs commit
  ```
- **pre-commit** - a `repo: local` hook with `entry: node .claude/hooks/quality_gate.mjs commit`,
  `language: system`, `pass_filenames: false`, `always_run: true`.

lint-staged next to it is fine for formatting; it sees staged files only and is no
replacement.

## Monorepos and worktrees

- `.claude/` belongs in the directory where Claude Code is started. The three scripts must
  exist in that directory's `package.json`; let them fan out (`turbo run lint`,
  `pnpm -r lint`).
- When the git root is above that directory, `.githooks/pre-commit` lives at the git root
  and names the path: `exec node packages/app/.claude/hooks/quality_gate.mjs commit`.
- In a linked git worktree the gate judges that worktree. It needs its own `node_modules`.

## Slow suites

All checks run at the same time and share `BUDGET_MS` (280 s; the hook timeout is 300 s,
raise both together). Beyond that, point the gate at a faster script: add `test:quick`
(unit tests only) and put that name in `SCRIPTS`. CI keeps the full suite. Do not drop
tests from the gate: lint and types both accept code that does the wrong thing.

## Other coding agents

The commit gate is a git hook, so it holds for Codex, Cursor, Gemini CLI, Grok and people
alike. Lint-on-edit, the end-of-turn gate and the approval question are Claude Code hooks;
for other agents a weakened gate is only printed as a note when committing. Make a person
approve those files on the pull request: list them in `CODEOWNERS` with required review.

## What it cannot stop

- An agent that sets out to defeat it: rewriting `.git/`, a commit made through an API, a
  shell script that hides `--no-verify`. Required CI checks are the layer it does not control.
- A test that keeps its name and checks less: a changed assertion is not reported.
- Code that is short, typed, tested and still wrong or badly named. Limits catch shape, not
  meaning. Review is still needed; it just no longer starts with a 300-line function.

## Rules to keep when editing the scripts

- **Report on edit, never rewrite.** A fix applied under the agent makes its next `Edit` fail
  on a stale file. The agent runs `npm run lint:fix` itself.
- **No `npx` in the edit hook.** It runs on every write; a download there stalls the session.
- **Not finished is not passed.** A timeout or crash shows "NOT verified" at the end of the
  turn and refuses the commit.
- **The script's budget stays below the settings timeout.** Claude Code treats a hook that
  hits its own timeout as no decision, and `onFailure: "block"` has no effect on `Stop`.
- **Bound the rounds yourself.** Claude Code's cap of 8 consecutive blocks starts over each
  time the agent calls a tool.
- Never run `tsc <file>` as a check: it ignores the tsconfig.

## Troubleshooting

| Symptom | Cause |
|---|---|
| Every shell command is refused with "Cannot find module" | `.claude/settings.json` is wired but the scripts are missing: copy them, or remove the entry |
| Bad commit went through | hook not executable, or `core.hooksPath` not set in this clone: `npm run prepare`, then `prove_gate.mjs` |
| `prove_gate.mjs`: "no lint rule limits this" | the limit is missing or only a warning in the linter config |
| Nothing happens on edit | matcher is case-sensitive (`Edit\|Write`), or the linter is not in `node_modules` |
| Edits made with `sed` or codegen are not linted | expected: `Edit\|Write` does not see the shell; the end-of-turn gate does |
| "could not finish" on every turn | a watch-mode `test` script, or a suite over the budget |
| The gate is red on old code | baseline it once; see step 5 of the skill |
| Hook scripts themselves are linted | exclude `.claude/` in the linter config |
| Windows | the checks start through the shell and work; git runs the `sh` hook through Git for Windows. The edit hook cannot start npm's `.cmd` shims and skips; the other layers still hold |
