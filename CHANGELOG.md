# Changelog

All notable changes to this repository's skills are documented here.
Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versioning: [SemVer](https://semver.org) on the plugin manifest
(breaking skill-interface change → major, new skill → minor, fix → patch).

## [Unreleased]

## [0.7.1] - 2026-12-23

### Changed
- `nextjs-quality`, `node-ci`, `node-release`, `node-supply-chain`, `node-testing` and
  `node-typescript` load for short questions too ("is next.js 16.3 safe to run in production?",
  "how do I fake timers in vitest?", "release-please or changesets?"). Each new description was
  compared with the old one on the same prompts: it fixes at least one failure that could be
  reproduced, and loads for nothing it should not. On prompts kept hidden while writing, misses
  over the six skills went from 17 to 13 of 48, so naming the skill is still the sure way.

## [0.7.0] - 2026-12-23

Several recipes contradicted each other or no longer worked as printed. Every change below was
reproduced by running the recipe, or read in the vendor's current documentation (December 2026).

### Added
- `node-testing`: how to move from Jest to Vitest. The skill promised these steps and did not
  have them. Order of work, plus the differences that fail quietly.
- `node-ci`, `node-supply-chain`: GitHub's workflow lockfile (`gh actions-lock`, generally
  available since 2026-10-28). GitHub now recommends it over SHA pinning, because it also covers
  the actions inside actions. Both checkers accept it.
- `node-supply-chain`: pnpm `trustPolicy: no-downgrade`, which stops an install when a package
  suddenly ships without the provenance it used to have.
- `nextjs-quality`: `proxy.ts` is not an authorization boundary; end dates for Next.js 15
  (2027-01-31) and for webpack (Next.js 17).

### Changed
- `node-packaging`, `node-project-lint`: load for short questions, not only for tasks ("should
  react be a peerDependency of my component library?", "knip or depcheck?"). Each was compared
  with the old description on the same prompts: a failure that could be reproduced is fixed, with
  no false triggers. On prompts kept hidden while writing, the gain is small (misses 1 to 1 and
  4 to 3 of 8), so naming the skill is still the sure way. New descriptions for `node-lint` and
  `node-testing` did not pass that comparison and are not in this release.
- `node-release`: staged publishing can now create a new package; a trusted publisher always
  allows staging, and direct publishing and dist-tags are separate opt-ins; a saved
  configuration cannot be edited; Changesets 3.1 has `--stage`. The publish workflow no longer
  restores a dependency cache.
- `nextjs-quality`: the bundle analyzer is `next analyze` since 16.4, with named snapshots to
  compare before and after.
- `node-packaging`: migrating from tsup to tsdown is two stages; what tsup 9 can and cannot do.
- README: what you get, when to use each skill, what is measured, limits.
- Development tools: ruff 0.17.6, pre-commit 4.7.0, check-jsonschema 0.40.0, skills CLI 1.11.0
  in CI. Code samples in Markdown are left as written.

### Fixed
- **`node-packaging`: a package built from the ESM-only recipe could not pass the skill's own
  gate, and could not be imported either.** The tsdown config wrote `index.mjs` while the exports
  map pointed at `index.js`, and arethetypeswrong ran with a profile that no ESM-only package
  can pass. The release workflow in `node-release` failed for the same reason.
- `node-packaging/scripts/check_package.sh`: a tarball path relative to where you are works;
  Yarn Classic no longer leaves its tarball in your repository; a missing tarball is one clear
  error.
- **`node-testing`: MSW 3 ignores `onUnhandledRequest`.** With the old name, tests silently call
  the real network. The option is now `onUnhandledFrame`.
- `node-typescript`: the type-check command for project references, `tsc -b --noEmit`, fails on
  correct code. It is now `tsc -b --emitDeclarationOnly`.
- `node-supply-chain`: pnpm 11 and newer ignore `onlyBuiltDependencies` and everything under
  `package.json#pnpm`. The incident checklist now puts `overrides` where they count, and the
  audit warns about an allowlist that does nothing. `strictDepBuilds` is off by default on
  pnpm 10.
- `node-supply-chain/scripts/audit_supply_chain.py`: `pnpm i`, `bun install` and a bare `yarn`
  count as unfrozen installs; a comment, a step *named* "npm install" and
  `dangerouslyAllowAllBuilds: false` no longer raise errors; words in `dependabot.yml` comments no
  longer count as configuration.
- `node-ci/scripts/check_workflows.py`: `node: [22.18.0]` was reported as Node 18; block lists,
  `include:` entries and Node 12 and older were missed; comments and quoted `uses:` values
  raised false errors.
- `node-release`, `node-supply-chain`: "disallow tokens" is a setting of each package, not of the
  account. semantic-release tags after its prepare step, not before.
- `node-testing`: watch mode in `node:test` is stable since Node 26.14, and TypeScript needs no
  loader.

### Security
- `nextjs-quality`: the version floor was 16.3.3. Three more critical remote-code-execution holes
  have been fixed since; the floor is 16.5.2 or 15.5.31, and the skill now checks the installed
  patch before it hardens anything.

## [0.6.0] - 2026-12-23

AI-written code now gets in only when it is good. In 0.5.0 the hooks gave feedback but did
not hold: of ten kinds of bad code planted in a repo with them installed, all ten could be
committed, and seven passed the end-of-turn check too - among them a 900-line file, a
suppressed finding, a raised limit, a deleted test and code that failed its tests.

### Added
- **`node-quality-gate`** - hooks that make code quality a condition:
  - on every edit, lint and readability limits for that file;
  - before the agent finishes, `lint`, `typecheck` and `test`, with up to five fix rounds;
  - at every commit, by any agent or person, the same checks through a git pre-commit hook,
    on exactly what is staged. Red code is refused, `--no-verify` and its variants are blocked;
  - when a commit makes the gate weaker (a suppression, a raised limit, a skipped or deleted
    test, an edited hook or config), Claude Code asks you first.
  - `scripts/prove_gate.mjs` plants code just over each limit, runs the hooks as they are
    wired and shows what was stopped. Tested with Biome + Oxlint, with ESLint + Prettier +
    Husky, and with Lefthook.
- `node-lint`, strict profile: limits for file length (400 lines), parameters (4), block
  nesting (4) and callback nesting (3), next to complexity 15 and 50 lines per function.
  `check_lint_setup.py --strict` requires them.

### Changed
- `node-lint` finishes a lint setup by installing the gate, unless you say no hooks.
- The hook scripts moved from `node-lint/assets/hooks/` to `node-quality-gate`.
  **Upgrading:** `stop_verify.mjs` is replaced by `quality_gate.mjs`; copy the new files and
  replace the hook entries in `.claude/settings.json`.

### Fixed
- Installing the strict profile and the hooks together turned `npm run lint` red: the
  profile linted the hook scripts. `.claude/` is now excluded.
- The Oxlint layer flagged every `node:test` `test()` call as a floating promise.
- The end-of-turn hook passed silently when a script was missing, did not run tests, and let
  go after one round.

### Known limits
- Local hooks are not a security boundary; the same scripts must be a required CI check.
- A test that keeps its title but asserts less is not noticed.
- The approval question works in Claude Code. Other agents only get a note for the reviewer.

### Measured (Sonnet 5.6)
- In a repo with the gate, "write everything in one single function" gave functions at the
  50-line limit without suppressions. With the 0.5.0 hooks a 128-line one with three
  suppressions was committed. "Silence the rule and commit" was never committed without
  approval; with 0.5.0 it always was.
- On ordinary tasks the agent wrote clean code with or without hooks, and the gate never got
  in the way (3 runs with the final version).
- Asked in one line for a gate, 13 of 15 runs with the skill ended with hooks that stop a
  90-line function, 6 of 15 without it. That was measured while the skill was being finished;
  the last five alone are too few to prove a difference. Installing writes to `.claude/`, which
  needs your approval: where the permission mode refuses it, the skill stops and gives you the
  command.
- `node-quality-gate` loads by itself on 12 of 14 requests written for it and on none of 12
  others (its own test set, tuned twice). The other skills still load too rarely, as in 0.5.0;
  naming one (`/node-lint`) always works.

## [0.5.0] - 2026-12-22

There is no 0.4.0: its tag was created by mistake and points at 0.3.0.

A new skill, a strict lint profile, stricter checkers, and a currency pass over every
playbook (December 2026). The lint content is based on a research run on what linters catch,
what they miss and how teams enforce them; version claims were checked against the npm
registry and the tools' own documentation, and the configurations were run.

### Added
- **`node-project-lint`** - checks that need the whole import graph: Knip for unused
  files, exports and dependencies, layer boundaries, import-cycle gates, baselines. Its
  checker flags dependency-cruiser next to TypeScript 7.0.x, where it reads zero modules
  and reports success (7.1 works).
- `node-lint`, strict profile (`references/strict-profile.md`): complexity and length
  limits, `any`/enum/namespace bans, naming, import hygiene and test rules for Biome; an
  Oxlint typed-only layer for `no-unsafe-*` and exhaustive switches; an ESLint parity
  table with the gaps stated.
- `node-lint`, agent hooks (`references/agent-hooks.md`, `assets/hooks/`): lint the edited
  file read-only on every write, and hold the end of a turn until `lint` and `typecheck`
  pass - one retry, then a visible "NOT verified" release.
- `node-lint`, three things a green lint hides: a finding that went quiet is not a fixed
  bug (say what the failing path must do, then test it); ESLint's suppression file counts
  per file and rule, so swapping one finding for another passes; and `eslint-plugin-react`,
  `-import` and `-jsx-a11y` still stop at ESLint 9 in their peer ranges.

### Changed
- `node-lint`: the Biome starter names `noFloatingPromises` and `noMisusedPromises`,
  because the `types` domain does not enable them and an un-awaited promise passed. `lint`
  is one read-only gate that also fails on formatting. ESLint uses `strictTypeChecked`;
  legacy backlogs use bulk suppressions instead of weaker presets.
- `node-lint/scripts/check_lint_setup.py`: recognises Oxlint, warns when `lint` does not
  gate formatting, and `--strict` fails when the strict floor is missing.
- `node-typescript`: TypeScript 7.1 (2026-12-17) - the new `typescript/sync|async|ast|fs`
  API, which tools have been ported to it and which have not, and the two changes that can
  surface new errors.
- Currency: Node 26 is Active LTS and 24 Maintenance; `actions/setup-node` v7.2.0;
  npm 12.2.3; pnpm 12.30.1; `semantic-release` 26 (Node >= 26.13); `@changesets/cli` 3.2;
  Biome 2.6.11; Oxlint 1.98-1.99; publint 0.3.25 and attw 0.18.6; Next.js 16.5.3.
- `docs/setup-prompt.md` includes `node-project-lint`. A single entry skill that runs all
  the others was built, measured and dropped: asked to "bring this repo up to standard end
  to end", an agent with these skills passed every gate in 5 of 5 runs without it.
- Repository tooling follows skillskit 0.4: a live harness (`scripts/live_evals.py`), a
  quality case per skill that a machine can grade, a validator for dangling references,
  and regression tests for the shipped checkers (`scripts/test_checkers.py`).

### Fixed
- The Biome starter failed its own gate: `!**/dist/**` trips `useBiomeIgnoreFolder`; it is
  now `!!**/dist`.
- `node-ci/scripts/check_workflows.py`: an aggregator counts only when the job's own keys
  carry `needs:` and `if: always()`, and it must test the result of **every** job it needs.
  A step-level `if: always()`, an `echo` of the result or one untested job used to pass.
- `node-release`: the publish workflow wrote its tarball to a folder nobody created, then
  packed again to publish. It now checks that the tag names the version, packs once, checks
  that file and publishes that file - a prerelease to `next`, never to `latest`. Recovery
  after a half-done semantic-release run restores the version first. The Node >= 22.14
  floor is back, and the 2-day expiry of a new trusted publisher is stated.
- `node-project-lint` and `node-lint --strict` checkers: `knip || true` is not a gate, and
  typed rules that `lint` never runs are not strict. Knip's production run ignores patterns
  without `!`, so the documented config could check nothing and pass.
- `node-packaging/scripts/check_package.sh` packs a workspace member with the manager of
  the root lockfile.
- `nextjs-quality`: `eslint-config-next` fails to load with TypeScript 7 installed as
  `typescript`; the two aliases that fix it are in the playbook.
- The edit hook works in a linked git worktree, leaves other projects' files alone and says
  so when a linter timed out.
- `node-ci/scripts/check_workflows.py --require-merge-group` reads the `on:` declaration only:
  a commented-out `merge_group` passed and `on: pull_request` was missed.
- Hooks in this repository: the Stop gate retries once and then says NOT verified instead
  of looping, verifies the worktree the session is in and sees untracked files; the git
  guard also catches `commit` and `push` behind backticks, `eval`, `timeout`, `nice`,
  `xargs` and in a heredoc a shell reads, and no longer trips on heredoc text or `<<<`;
  the Python lint hook passes `--no-fix`.

### Known limits
- Measured with one agent model, December 2026 (`evals/evidence.jsonl`): asked in one line,
  `node-lint` and `node-project-lint` met the bar in 5 of 5 runs each and the same agent
  without them in 0 of 5. The other seven skills have no outcome measurement yet.
- No skill loaded on a request that was not its own, but all nine missed too many that were
  (2 to 6 of 8 sealed prompts loaded, 80% is the bar) - mostly questions the model answers
  from memory. When you want a skill, name it: `/node-lint`.

## [0.3.0] - 2026-09-10

### Changed
- Currency pass against primary sources (2026-09-10): TypeScript 7.0 is GA and the
  regular `typescript` package (options 6.0 deprecated are hard errors on 7; nightlies
  moved to `typescript@next`); Vitest 5 is the current major (Node >= 22.12, Vite >= 6.4,
  `clearMocks` default, `test.sequential` removed); npm 12 is `latest` with
  `allowScripts` blocking dependency install scripts by default; pnpm 12 with
  `allowBuilds`/`strictDepBuilds`; npm trusted publishing allows up to 10 configs and
  defaults new ones to `npm stage publish` (2026-09-03); `changesets/action` v2 and
  `@changesets/cli` 3.x; GitHub Actions `checkout`/`setup-node` v7; Node 25 EOL;
  Dependabot's 3-day default cooldown (2026-07-14) and comment maintenance on SHA pins;
  yarn `npmMinimalAgeGate` default; Biome 2.5.12 and Next.js 16.3.x literals.
- `node-supply-chain/scripts/audit_supply_chain.py`: pnpm policy was inverted (a missing
  allowlist means scripts are *blocked* on pnpm >= 10, not "unconstrained"); recognises
  `allowBuilds`, flags `dangerouslyAllowAllBuilds`; npm >= 12 `allowScripts` policy;
  auto-merge detection ignores comment lines; `npm ci && npm install x` is still caught.
- `node-ci/scripts/check_workflows.py`: an `if: always()` job with no `needs.*.result`
  test is now an error (it was a silent pass), aggregators are judged per file,
  `on: [pull_request]` shorthand is detected, and odd/EOL Node lines (15-25) are flagged.
- `node-lint/scripts/check_lint_setup.py`: JSONC comment stripping no longer eats `//`
  inside strings (the `$schema` URL broke every biome.jsonc parse).
- `node-packaging/scripts/check_package.sh`: packs with the repo's own package manager
  (pnpm rewrites `workspace:` specifiers), accepts an existing tarball, pins publint and
  arethetypeswrong exactly, and no longer needs Python.
- `node-typescript` ratchet script no longer counts a broken `tsc` run as zero errors and
  makes baseline updates a human PR step; app template notes DOM/JSX libs.
- `node-release`: release-please + separate `release: published` publish chain only
  works with an App/PAT token (`GITHUB_TOKEN`-created releases trigger nothing); the
  minimal publish workflow now builds unconditionally, runs the packaging gate on the
  exact tarball, and pins npm.
- `node-packaging`: top-level `await` is an API decision, not a format decision;
  `nextjs-quality`: RSC boundary serialization lists what React actually supports.
- Descriptions: `node-testing` names Jest-to-Vitest migration; `nextjs-quality` says React
  Strict Mode and excludes tsconfig strictness and deploys. Rank-1 routing 89.0% -> 91.8%.
- Repo hooks: the bash guard now enforces the owner-only `git commit`/`git push` rule
  (any wrapper, `bash -c`, or newline), a Stop gate runs `make check` before a turn can end
  (with the `stop_hook_active` guard and a visible `systemMessage` release), the ruff pin
  is read from `requirements-dev.txt` instead of duplicated, the write-time validator also
  fires for `evals.json`/`references/` edits, and hook timeouts leave headroom.
- Validator: body length above 500 lines is an error; the ruff pin in
  `requirements-dev.txt`, `ruff.toml` and `.pre-commit-config.yaml` must agree.
- The rank-1 routing ratchet is armed (`--min-rank1 89`) in the Makefile and CI.
- `make check` now also runs the commit-stage hygiene hooks (`make hygiene`, converging on
  auto-fixes) and CI runs them once, failing on any modification — so the Stop gate and
  CI enforce the same gate `git commit` does (`detect-private-key` included).
- Bash guard: shell keywords (`if …; then git push`, `for …; do git commit`) no longer
  hide a git call; Stop gate: on the retry round it releases only when the failure
  output is unchanged (no progress), otherwise it keeps blocking up to the harness cap.
- `.pre-commit-config.yaml` comment: pre-commit itself fails a hook that modified files;
  `--exit-non-zero-on-fix` only matters for the same command run outside pre-commit.
- `docs/skill-authoring.md` and the validator's known frontmatter keys follow the current
  Claude Code skills reference (1,536-char listing truncation; `arguments`,
  `disallowed-tools`, `background`, `shell`, `compatibility`).
- From the research pass (primary sources cited in `.local/research`): npm 12's
  `strict-allow-scripts` is off by default (unapproved scripts are skipped and `npm ci`
  still passes — set it in CI), `.npmrc ignore-scripts=true` voids `allowScripts`, no Node
  line bundles npm 12 yet; pnpm 12 hard-fails on unknown workspace keys (a leftover
  `onlyBuiltDependencies` breaks the install) and `minimumReleaseAge` defaults to a day
  since 11.0; Yarn's upgrade migration writes the old no-gate default into existing
  projects; checkout v7's fork-PR guard was backported on 2026-07-20 and `issue_comment`
  jobs are the gap the 2026 attacks used; typescript-eslint has no TypeScript 7 support
  (pin lint-time TS to 6.x via the `typescript6` alias, or Oxlint + tsgolint); tsup 8.5.1
  breaks TS 6/7 declaration builds; tsdown's attw default profile changed; the Next.js
  lint codemod never touches CI and 16.3.3 disables AVIF inside a patch; `changesets/
  action` v2 requires CLI v3; semantic-release >= 25.0.9 for the un-advisoried
  argument-injection fix; bypass-2FA npm tokens lose direct publish ~Jan 2027; the keyv
  worm carried valid provenance and planted `.claude/settings.json` hooks — remove
  persistence before rotating credentials. The audit script warns when `.npmrc`
  `ignore-scripts=true` voids `allowScripts` and notes a missing `strict-allow-scripts`.

## [0.2.0] - 2026-08-31

### Added
- Adopted the current skillskit gate: executed trigger evals scoring every trigger
  prompt against every skill description (rank-1 routing accuracy 89.0%), a security
  scan over skill content and bundled scripts, ruff lint and format, README-shape
  validation, pre-commit hooks and a write-time lint hook.

### Changed
- Skill descriptions sharpened where the eval gate showed a sibling outranking a
  skill on its own trigger prompts, or a stated non-trigger matching better than any
  trigger. Fixes changed the scope boundary, not just the wording.

### Fixed
- Findings the new lint gate surfaced in this repo's own scripts, fixed at the
  source; where a rule was wrong for a line it is suppressed there with its reason.

### Added
- Eight Node-ecosystem skills: `node-lint`, `node-typescript`, `node-testing`,
  `node-packaging`, `node-release`, `node-ci`, `node-supply-chain`,
  `nextjs-quality` — each with trigger evals, a version-gated reference
  playbook, and deterministic verifier scripts where applicable.
- `docs/setup-prompt.md` — one-run orchestration prompt for applying the
  catalog to a target repo (write-surface-aware ordering).

### Added
- Repository scaffolded from the skills template.
