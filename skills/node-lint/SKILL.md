---
name: node-lint
description: Sets up and tunes the lint and format setup for Node/TypeScript - Biome, Oxlint type-aware rules, or ESLint flat config plus Prettier; a strict profile with complexity limits, import sorting, migrations. Use when the user asks to set up, fix or tighten linting, formatting, lint rules, a slow linter, ESLint, Biome, Oxlint or Prettier. Not for Next.js apps, type checking, tests, or dead-code checks.
license: MIT
argument-hint: [biome|eslint|strict|migrate|tune]
---

# node-lint

Sets up lint + format so they catch real defects instead of fighting each other.
The failures this skill fixes: models write legacy `.eslintrc` configs that current
ESLint majors no longer load, mix two formatters, claim Biome replaces type
checking, reset intentional rule customizations during migrations, and ship a
"recommended" preset that never flags an un-awaited promise.

## When NOT to use

- Next.js apps → `nextjs-quality` owns `eslint-config-next` and RSC rules.
- Type checking / tsconfig → `node-typescript` (Biome's type-aware rules are not
  a `tsc` replacement — never claim otherwise).
- Test setup → `node-testing`; CI workflow authoring → `node-ci`.
- Unused files/exports/dependencies, import cycles as a policy, layer boundaries →
  `node-project-lint`.
- Hooks that enforce the lint on agents and commits → `node-quality-gate`.

## Workflow

1. **Detect before choosing.** Package manager (lockfile), existing configs
   (`.eslintrc*`, `eslint.config.*`, `biome.json*`, `.prettierrc*`), framework,
   and plugin needs (a11y, imports, framework-specific). Plugin needs decide the
   tool: read the decision table in `references/lint-playbook.md`.
   - **Biome** — one tool for lint+format, fastest path for TS libraries/apps
     without exotic plugin needs. Add **Oxlint `--type-aware`** as a typed-only
     layer: Biome has no unsafe-`any` or exhaustive-switch rules.
   - **ESLint (flat config only — modern majors do not load eslintrc) +
     Prettier** — when the plugin ecosystem is required; `strictTypeChecked`.
   - Never two formatters; never ESLint stylistic rules alongside a formatter.
2. **Write the explicit config** from the playbook's starter blocks — full config,
   no reliance on version-varying defaults. When the user wants strict, maximum or
   "as much as lint can catch", write `references/strict-profile.md` instead: that
   is the floor, tighten from there, never ship less under that name. Whatever the
   stack, the promise rules (floating, misused) are on by name — Biome's `types`
   domain does not enable them. `npm run lint` is one read-only gate that fails on
   warnings **and** formatting (`biome ci`, or `eslint --max-warnings=0 &&
   prettier --check`); `lint:fix` is the writing twin.
3. **Migrations** (when an old setup exists): follow the playbook's path —
   official flat-config migrator or `biome migrate eslint`. Diff the effective
   rule set; preserve intentional customizations; run on the whole codebase and
   triage new findings before deleting the old config.
4. **Verify**:
   ```bash
   python3 "${CLAUDE_SKILL_DIR}/scripts/check_lint_setup.py"   # add --strict for the strict profile
   ```
   plus a clean `npm run lint`. Prove the typed rules once: add an un-awaited
   async call, see the gate fail, remove it.
5. **Make it binding.** A limit nobody is stopped by is a suggestion. When the task is to
   set up or tighten linting, finish with `node-quality-gate`: hooks that hold AI-written
   code to these limits on every edit, before the agent finishes and at every commit. Skip
   it when the user said no hooks, or only asked to fix findings or compare tools; not
   installed → name it in the report.
6. **Report** the tool choice rationale, rules deliberately disabled, and where
   CI should call the scripts (route the workflow wiring to `node-ci`).

## Output spec

One linter + one formatter, explicit committed config, scripts wired, zero
errors/warnings on the current codebase (or a documented triage list), no
leftover legacy config files, editor settings noted.

## Gotchas

- Flat config resolves relative to each linted file's directory in current
  ESLint majors — monorepo packages can carry their own config layers.
- `biome migrate eslint` maps what it can; rules without Biome equivalents are
  dropped silently — always diff and list them.
- Version-gate everything: tool majors move fast; the playbook marks claims that
  must be re-verified against official docs at use time.
- A lint pass that only silences rules is a failure — tune by fixing signal.
  Legacy backlog → baseline it (`eslint --suppress-all`, `biome lint --suppress
  --reason=...`) and keep the rule at `error`; never downgrade the rule.
- **A finding that went quiet is not a fixed bug.** The easy edit — catch and log,
  `void promise`, a cast, an optional chain — often clears the rule and keeps the
  defect. Before editing, say what must happen on the failing path (propagate, retry,
  reject); after, run a test that takes that path. Lint passing proves neither.
- `biome lint .` does not check formatting or import order; a `lint` script built
  on it lets both through CI.

## Files

- `references/lint-playbook.md` — decision table, explicit starter configs,
  migration paths, tuning discipline.
- `references/strict-profile.md` — the strict floor: tested Biome config, Oxlint
  typed-only layer, compiler flags, React/Tailwind add-ons, ESLint parity table,
  baselining on existing code.
- `scripts/check_lint_setup.py` — deterministic sanity checks (single formatter,
  no legacy+flat config coexistence, `lint` gates formatting, scripts wired;
  `--strict` requires the strict floor); non-zero exit on violations.
