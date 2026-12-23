---
name: node-project-lint
description: Adds whole-project checks for Node/TypeScript and answers questions about them - Knip for dead code, unused files, exports and dependencies; architecture layer boundaries; circular-import gates with dependency-cruiser. Use when the user asks to find dead code or unused or unlisted dependencies, add Knip, keep one layer from importing another, or block import cycles, however short the question (which tool, does anybody use this exported function, do import cycles matter). Not for rule or formatter configuration or vulnerability audits.
license: MIT
argument-hint: [unused|boundaries|cycles]
---

# node-project-lint

Checks that need the whole import graph: what nothing uses, and what must not import
what. The failures this skill fixes: models run Knip with no entry points and delete
live code on its word, invent a layered architecture the repo does not have, and
trust a dependency-cruiser run that silently read zero files.

## When NOT to use

- Per-file lint rules, formatting, unused *imports* inside a file → `node-lint`.
- `noUnusedLocals` and other tsconfig flags → `node-typescript`.
- Vulnerable, malicious or outdated dependencies → `node-supply-chain`.
- Next.js server/client boundaries → `nextjs-quality`. Bundle size → not this skill.

## Workflow

1. **Detect.** Package manager, workspaces, the installed `typescript` version, the
   linter already in use (`biome.json`, `eslint.config.*`), framework and test
   runner, and every real entry point (`main`/`exports`/`bin`, server start file,
   route conventions, scripts).
2. **Unused code and dependencies — Knip.** Install pinned, write `knip.json` with
   explicit `entry` and `project` (blocks in `references/project-lint-playbook.md`).
   Run **report-only first**. A finding is true only once entries are right: resolve
   every configuration hint, fix entries or plugin config for false positives, and
   use `ignore*` keys only with a reason. Show the list before removing anything;
   `knip --fix` and file removal need the user's go-ahead.
3. **Boundaries — only the ones the user states.** Ask if none are stated; never
   derive layers from folder names. Encode each as "X must not import Y":
   - already on Biome or ESLint → a path-scoped restricted-imports rule (no new
     tool, same gate);
   - many rules, a monorepo, or rules about dependency *type* → dependency-cruiser.
4. **Cycles.** Biome `noImportCycles` or `import-x/no-cycle` where a linter is
   present; dependency-cruiser's `no-circular` otherwise. One tool, not two.
5. **Prove each rule.** Plant one violation, see the command exit non-zero, remove
   it. With dependency-cruiser also read the summary line: `0 modules cruised` is
   a broken setup, not a clean one.
6. **Gate.** Existing violations → baseline (playbook), never a weakened rule. Wire
   one read-only script (`lint:project`) and hand the CI step to `node-ci`.
7. **Verify**:
   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scripts/check_project_lint.py"
   ```

## Output spec

Pinned tools, committed config with real entry points, a `lint:project` script that
exits non-zero on findings, each boundary shown failing once, a baseline file or a
clean run, and a short list of what was ignored and why.

## Gotchas

- dependency-cruiser 18.9 cannot read TypeScript with `typescript` 7.0.x installed
  (it needs `<7.0.0` or `>=7.1.0`): it warns, cruises nothing and exits 0. Check the
  installed version before choosing it.
- Knip's unused-export findings on a published library are its public API. Mark
  entries properly (`--include-entry-exports` is the opposite, deliberate choice).
- Unused devDependencies are often tools called only from CI or config Knip has no
  plugin for. Confirm with a repo-wide search before removing.
- Duplicate-code percentages make poor gates; report them, do not block on them.

## Files

- `references/project-lint-playbook.md` — Knip config and triage, boundary rules
  for Biome, ESLint and dependency-cruiser, cycle gates, baselines, scripts.
- `scripts/check_project_lint.py` — checks the tools are pinned, configured and
  wired, and flags the TypeScript 7.0 / dependency-cruiser trap; non-zero exit on
  violations.
