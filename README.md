<p align="center">
  <img src="assets/icon.svg" alt="node-skills icon" width="128"/>
</p>

# Node Skills

**Make coding agents deliver Node.js and TypeScript work you would merge: strict lint and types, tests that can fail, packages that resolve, releases without tokens, and hooks that refuse the rest.**

[Quick start](#quick-start) · [The quality gate](#ai-code-gets-in-only-when-it-is-good) · [Skills](#skills) · [What is measured](#what-is-measured) · [Limits](#limits)

[![CI](https://github.com/Paldom/node-skills/actions/workflows/ci.yml/badge.svg)](https://github.com/Paldom/node-skills/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![skills.sh](https://skills.sh/b/Paldom/node-skills)](https://skills.sh/Paldom/node-skills)

🤖 **agent writes code** → 🚦 **lint, types, tests, size limits** → 📦 **a package that resolves** → 🚀 **a release without tokens**

Ten [Agent Skills](https://agentskills.io) for people who maintain Node.js, TypeScript, Next.js or React projects with a coding agent (Claude Code, Codex, Cursor and others). An agent left alone sets these tools up from memory, and that memory is often a major version behind. Each skill carries what changed, with a link to the source, and six of them end in a script that checks the result.

## What you get

- 🚦 **Bad AI code stays out.** Hooks check function length, complexity, lint, types and tests on every edit, before the agent finishes and at every commit.
- 🧹 **Lint that finds bugs.** Forgotten `await`s, unsafe `any`, dead code and import cycles fail the build.
- 🧪 **Tests and CI that can go red.** Coverage thresholds stop the run, and the one required check fails when a job failed, was cancelled or never ran.
- 📦 **Packages your users can import.** The format decision, the exports map, the build output and the packed tarball are checked against each other.
- 🚀 **Releases without stored secrets.** npm trusted publishing with provenance, including the first publish, which it cannot do for you.
- 🔒 **Fewer ways in for a bad dependency.** Cooldowns, install-script allowlists, pinned Actions, and a checklist for the day a package is compromised.

## Quick start

You need Node.js for `npx` and an agent that reads Agent Skills. The checks also use `python3` 3.10 or newer.

```bash
npx skills add Paldom/node-skills
```

Then ask in plain words, or call a skill by name:

```text
make sure Claude can only commit good code here
/node-lint strict
/node-ci new
our users get ERR_REQUIRE_ESM from our package, fix it
```

A skill does not always load by itself. Naming it always works: `/node-lint`, or `/node-skills:node-lint` when installed as a plugin.

To bring a whole repository up to standard in one run, paste the [setup prompt](docs/setup-prompt.md). It runs the skills in an order that keeps them from overwriting each other, and leaves every change uncommitted for you to review.

| Other ways to install | Command |
| --- | --- |
| Specific agents | `npx skills add Paldom/node-skills -a codex -a cursor` |
| Claude Code plugin | `/plugin marketplace add Paldom/node-skills`, then `/plugin install node-skills@node-skills` |
| GitHub CLI 2.90 or newer | `gh skill install Paldom/node-skills` |
| One skill, pinned to a release | `gh skill install Paldom/node-skills node-lint --pin v0.7.1` |

## AI code gets in only when it is good

[node-quality-gate](skills/node-quality-gate/) installs hooks that hold coding agents to
measurable limits - 50 lines per function, 400 per file, cognitive complexity 15, 4
parameters, blocks 4 deep - plus lint, types and tests:

| When | What happens to bad code |
| --- | --- |
| The agent edits a file | It gets the findings back at once |
| The agent wants to finish | It has to keep working |
| Anyone commits | Git refuses |
| The agent silences a rule, raises a limit or deletes a test | You are asked first |

Ask for it in one line - "make sure Claude can only commit good code here" - and it ends by
trying to get bad code past itself:

```
ok   git refuses to commit a function of 51 lines
ok   cognitive complexity 16 (limit 15)
ok   git commit --no-verify
ok   a suppression on a long function
gate proven: 17 checks
```

## Skills

| Skill | Use it when | What you get | Try |
| --- | --- | --- | --- |
| [node-quality-gate](skills/node-quality-gate/) | Agents commit long functions, skip checks or silence rules | Hooks that check every edit, every finish and every commit, and ask you before a rule is weakened | `/node-quality-gate install` |
| [node-lint](skills/node-lint/) | There is no linter, a slow one, or one that misses real bugs | Biome, Oxlint type-aware rules, or ESLint flat config + Prettier; a tested strict profile; migrations | `/node-lint strict` |
| [node-project-lint](skills/node-project-lint/) | Nobody knows which files, exports or dependencies are still used | Knip with real entry points, layer boundaries you state, import-cycle gates | `/node-project-lint unused` |
| [node-typescript](skills/node-typescript/) | A tsconfig was copied, or strict mode is off | An explicit tsconfig that fits how the code is used, a type-check gate, a step-by-step path to strict | `/node-typescript strictify` |
| [node-testing](skills/node-testing/) | There are no tests, an old Jest setup, or coverage nobody acts on | Vitest or `node:test`, coverage that fails the run, React Testing Library, network mocks that do not leak | `/node-testing coverage` |
| [node-packaging](skills/node-packaging/) | You publish a library, or users cannot import it | ESM-only or dual decided from your `engines`, exports map, tsdown build, publint and arethetypeswrong on the real tarball | `/node-packaging check` |
| [node-release](skills/node-release/) | Publishing is manual or needs an `NPM_TOKEN` | Changesets, semantic-release or release-please with npm trusted publishing (OIDC), first publish included | `/node-release migrate-oidc` |
| [node-ci](skills/node-ci/) | You need CI, or required checks and merge queues misbehave | GitHub Actions with a Node matrix from `engines`, caching, one check that fails closed | `/node-ci new` |
| [node-supply-chain](skills/node-supply-chain/) | You want fewer supply-chain risks, or a dependency was compromised | Dependabot with a cooldown, install-script policy for your package manager, pinned Actions, incident checklist | `/node-supply-chain harden` |
| [nextjs-quality](skills/nextjs-quality/) | A Next.js App Router app goes to production, or `use client` spread everywhere | An upgrade past known vulnerabilities, a hardened `next.config`, Next's own lint rules, small client islands, measured bundle work | `/nextjs-quality harden` |

## What is measured

The same one-line request was given to an agent with and without the skill, and a script graded the resulting repository.

| Skill | Passed without it | Passed with it | Task |
| --- | --- | --- | --- |
| `node-lint` | 0 of 5 | **5 of 5** | A lint gate that also covers formatting and un-awaited promises |
| `node-project-lint` | 5 of 10 | **10 of 10** | A dead-code gate (0 of 5 without, 5 of 5 with) and import boundaries (5 of 5 either way) |
| `node-quality-gate` | 6 of 15 | **13 of 15** | Hooks that stop a 90-line function |

<sub>Claude Sonnet 5.6 in Claude Code, 22 and 23 December 2026 · records in each skill's <code>evals/evidence.jsonl</code> · method in <a href="docs/evals.md">docs/evals.md</a></sub>

These are small samples on one model, and the `node-quality-gate` runs were made while the skill was still being finished. The other seven skills have no such measurement yet. Their main configurations and all their scripts were run on small test projects, which shows that they work, not that an agent does better with them. The publish workflow was replayed up to the upload, never against npm itself.

## Limits

- CI and release workflows are written for GitHub Actions only.
- No end-to-end browser tests (use [Playwright](https://playwright.dev)), no deployment, no Vite or monorepo skill.
- The hooks run on your machine and are not a security boundary. Make the same three scripts a required check in CI.
- Tool versions age. The playbooks date their claims and link the page to check; version numbers were last verified in December 2026.

## Repository structure

```
skills/           # one folder per skill: SKILL.md, evals/, references/, scripts/
docs/             # setup prompt, authoring guide, eval method
scripts/          # validator, eval scorer and tests behind `make check`
.claude/          # hooks and skills for working on this repo
.claude-plugin/   # plugin and marketplace manifests
```

Agent instructions are in [AGENTS.md](AGENTS.md). `make check` runs the full gate; CI runs the same one on every PR.

## Contributing and support

Contributions are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) has the skill-proposal process and the PR checklist, and the [Code of Conduct](CODE_OF_CONDUCT.md) applies. Questions go to [SUPPORT.md](SUPPORT.md), bugs and proposals to the [issue templates](../../issues/new/choose), security problems privately as [SECURITY.md](SECURITY.md) describes.

## License

[MIT](LICENSE) © 2026 Paldom

<!-- attribution:start -->
---

[![Built with skillskit](https://img.shields.io/badge/built%20with-skillskit-F5A623)](https://github.com/Paldom/skillskit)

Scaffolded with [skillskit](https://github.com/Paldom/skillskit) — eval-first Agent
Skills tooling. This line is yours to delete; nothing checks for it.
<!-- attribution:end -->
