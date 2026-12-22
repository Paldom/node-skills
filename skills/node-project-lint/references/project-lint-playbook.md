# Project-level lint playbook — Node/TypeScript

Checks that need the whole import graph. Blocks were run with Knip 6.56.0,
dependency-cruiser 18.9.1 and Biome 2.6.11 (2026-12-16); re-verify flags with
`--help` after an upgrade.

## Contents

- [1. Which tool for which check](#1-which-tool-for-which-check)
- [2. Knip — unused files, exports, dependencies](#2-knip--unused-files-exports-dependencies)
- [3. Boundaries with the linter you already have](#3-boundaries-with-the-linter-you-already-have)
- [4. dependency-cruiser](#4-dependency-cruiser)
- [5. Scripts and CI](#5-scripts-and-ci)

## 1. Which tool for which check

| Check | First choice | When to pick the other |
|---|---|---|
| Unused files, exports, types | Knip | — |
| Unused / unlisted dependencies | Knip | — |
| Import cycles | The linter's rule (Biome `noImportCycles`, `import-x/no-cycle`) | dependency-cruiser `no-circular` if no linter has one |
| "X must not import Y" | Path-scoped restricted imports in the linter | dependency-cruiser for many rules or a monorepo |
| Production code importing devDependencies | `knip --production --strict` (plain `knip` does not flag it) | dependency-cruiser `not-to-dev-dep` |
| Orphan modules | Knip (unused files) | dependency-cruiser `no-orphans` |

Do not gate on duplicate-code or comment-density numbers; they are reports.

## 2. Knip — unused files, exports, dependencies

`npm i -D -E knip`

```jsonc
// knip.json
{
  "$schema": "https://unpkg.com/knip@6/schema.json",
  "entry": ["src/server.ts!", "scripts/*.ts"],
  "project": ["src/**/*.ts!", "scripts/**/*.ts"]
}
```

- Knip already reads `main`, `exports`, `bin` and `scripts` from `package.json` and
  has plugins for most frameworks and test runners. List in `entry` only what those
  miss; a "Remove redundant pattern" hint means an entry is already known.
- **`!` marks shipped code.** `knip --production` ignores your patterns that do not end
  in `!`; what is left are the entries plugins and the `start` script supply, which can be
  no source file at all - and that run passes. The normal run uses both kinds. Check once with `npx knip --production --debug`.
- `project` is the set of files that count as "could be unused". Too narrow hides
  dead files; too wide reports build output.
- Monorepo: one `workspaces` map with per-package `entry`/`project`; filter a run
  with `--workspace <name>`.

Run order:

```bash
npx knip --no-exit-code      # 1. report only; read it
npx knip --dependencies      # 2. just unused/unlisted dependencies - the safest wins
npx knip --files             # 3. unused files
npx knip --exports           # 4. unused exports and types
npx knip                     # 5. the gate: exit 1 on any issue
```

Triage rules:

- Every finding is a claim about the *configuration* until entries are right. Fix
  configuration hints first (`--treat-config-hints-as-errors` in CI keeps them fixed).
- A false positive means a missing entry or plugin setting. `ignore`,
  `ignoreDependencies` and `ignoreExportsUsedInFile` are last resorts, each with a
  comment saying why.
- `--production` checks only shipped code (no tests, no devDependencies); add
  `--strict` to also require each workspace to list its own dependencies.
- `--fix` edits files, and `--allow-remove-files` deletes them. Show the report and
  get a yes before either; run them on a clean working tree.

## 3. Boundaries with the linter you already have

A boundary is one sentence the user said: "domain must not import infra". Encode
that sentence, nothing more.

Biome — an override scoped to the importing side:

```jsonc
// biome.json
{
  "overrides": [
    {
      "includes": ["src/domain/**"],
      "linter": {
        "rules": {
          "style": {
            "noRestrictedImports": {
              "level": "error",
              "options": {
                "patterns": [
                  { "group": ["**/infra", "**/infra/**"], "message": "domain must not import infra" }
                ]
              }
            }
          }
        }
      }
    }
  ]
}
```

ESLint flat config — the same thing with the core rule:

```js
{
  files: ["src/domain/**"],
  rules: {
    "no-restricted-imports": ["error", {
      patterns: [{ group: ["**/infra", "**/infra/**"], message: "domain must not import infra" }],
    }],
  },
}
```

- Patterns match the import *specifier* as written: list both the folder
  (`**/infra`, an index import) and its contents (`**/infra/**`), and give path
  aliases their own entry (`@/infra/**`).
- Banned packages work the same way with `paths` (for example forbid a raw database
  client everywhere except the one module that owns it).
- Cycles: Biome `suspicious/noImportCycles` (needs the `project` domain) or
  `import-x/no-cycle`. Both are in the strict profile of `node-lint`.

## 4. dependency-cruiser

Use it when rules outgrow path patterns: many layers, rules by dependency type,
monorepo package boundaries, or a graph to look at.

`npm i -D -E dependency-cruiser`

```js
// .dependency-cruiser.cjs
/** @type {import('dependency-cruiser').IConfiguration} */
module.exports = {
  forbidden: [
    { name: "no-circular", severity: "error", from: {}, to: { circular: true } },
    {
      name: "domain-not-to-infra",
      severity: "error",
      comment: "domain stays free of I/O",
      from: { path: "^src/domain" },
      to: { path: "^src/infra" },
    },
    {
      name: "not-to-dev-dep",
      severity: "error",
      from: { path: "^src", pathNot: "\\.test\\.ts$" },
      to: { dependencyTypes: ["npm-dev"] },
    },
    { name: "not-to-unresolvable", severity: "error", from: {}, to: { couldNotResolve: true } },
  ],
  options: {
    doNotFollow: { path: "node_modules" },
    tsPreCompilationDeps: true,
    tsConfig: { fileName: "tsconfig.json" },
  },
};
```

```bash
npx depcruise src --config .dependency-cruiser.cjs
```

- **Read the summary line.** dependency-cruiser 18.9 supports `typescript`
  `>=2.0.0 <7.0.0 || >=7.1.0 <8.0.0`. With 7.0.x installed it prints a
  `missing-tsc-transpiler` warning, reports `0 modules, 0 dependencies cruised`
  and "no dependency violations found". Either move to TypeScript 7.1+ or use
  Section 3.
- `tsPreCompilationDeps: true` keeps type-only imports in the graph; without it a
  type import across a boundary is invisible.
- `no-orphans` overlaps Knip's unused files; pick one.
- Existing violations: `npx depcruise src --config .dependency-cruiser.cjs
  --baseline` writes `.dependency-cruiser-known-violations.json`; run the gate with
  `--ignore-known` and commit the file. `--baseline-mode shrink-only` lets it only
  get smaller.
- `npx depcruise src --config .dependency-cruiser.cjs -T mermaid` prints the graph
  for a review, which is the quickest way to agree on boundaries before writing them.

## 5. Scripts and CI

```jsonc
// package.json (scripts)
{
  "scripts": {
    "lint:project": "knip && knip --production --strict && depcruise src --config .dependency-cruiser.cjs"
  }
}
```

Drop the `depcruise` half when boundaries live in the linter, and the
`--production --strict` pass if dependency placement is not enforced. Add
`--ignore-known` to `depcruise` only after a baseline file exists and is committed —
without the file the command fails. Keep `lint:project`
separate from `lint`: it is slower and reads the whole graph, so CI runs it as its own
step (`node-ci` wires it). Pin both tools exactly; a Knip minor can add plugins that
change the findings.
