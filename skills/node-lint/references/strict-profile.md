# Strict lint profile — Node/TypeScript

The floor for a repo that wants lint to catch as much as it reasonably can. Every
block below was run against Biome 2.6.11, Oxlint 1.98.0 + oxlint-tsgolint 7.0.2009 and
TypeScript 7.0.2 (2026-12-16), and again with Oxlint 1.99.0 + oxlint-tsgolint
7.1.2000 on TypeScript 7.1.2 (2026-12-22). Re-verify rule names after a tool upgrade: an unknown
rule is a config error in Biome, so a clean `biome ci` proves the names.

## Contents

- [1. What the floor covers](#1-what-the-floor-covers)
- [2. Layer 1 — Biome strict](#2-layer-1--biome-strict)
- [3. Layer 2 — typed rules via Oxlint](#3-layer-2--typed-rules-via-oxlint)
- [4. Compiler floor](#4-compiler-floor)
- [5. Scripts and gate](#5-scripts-and-gate)
- [6. Add-ons: React, Tailwind, CSS](#6-add-ons-react-tailwind-css)
- [7. ESLint-only parity](#7-eslint-only-parity)
- [8. Adopting on existing code](#8-adopting-on-existing-code)

## 1. What the floor covers

| Class | Enforced by |
|---|---|
| Readability limits (cognitive complexity, function and file length, parameters, nesting, nested ternaries) | Biome |
| Type safety without type info (`any`, non-null `!`, enums, namespaces) | Biome + `tsc` |
| Promise safety (floating, misused) | Biome nursery **and** Oxlint typed |
| Unsafe `any` flow, exhaustive switches, needless conditions | Oxlint typed (Biome has no equivalent) |
| Imports (cycles, unused, barrels, `export *`, CommonJS, `node:` protocol) | Biome |
| Runtime hygiene (`console`, `process.env`, `alert`, `delete`, param reassign) | Biome |
| Naming (identifiers and file names) | Biome |
| Tests (focused/skipped tests, duplicate hooks, exports from tests) | Biome `test` domain |
| Formatting and import order | Biome formatter + assist |

Unused files/exports/dependencies and layer boundaries are project-level checks:
`node-project-lint`.

## 2. Layer 1 — Biome strict

`npm i -D -E @biomejs/biome`. Everything is `error`: a warning that never fails a
build gets ignored.

```jsonc
// biome.json — match $schema to the installed version
{
  "$schema": "https://biomejs.dev/schemas/2.6.11/schema.json",
  "vcs": { "enabled": true, "clientKind": "git", "useIgnoreFile": true },
  "files": { "includes": ["**", "!!**/dist", "!!**/coverage", "!!**/.claude"] },
  "formatter": {
    "enabled": true,
    "indentStyle": "space",
    "indentWidth": 2,
    "lineWidth": 100,
    "lineEnding": "lf"
  },
  "javascript": {
    "formatter": { "quoteStyle": "double", "semicolons": "always", "trailingCommas": "all" }
  },
  "linter": {
    "enabled": true,
    "domains": { "project": "recommended", "types": "all", "test": "recommended" },
    "rules": {
      "preset": "recommended",
      "complexity": {
        "noExcessiveCognitiveComplexity": {
          "level": "error",
          "options": { "maxAllowedComplexity": 15 }
        },
        "noExcessiveLinesPerFunction": {
          "level": "error",
          "options": { "maxLines": 50, "skipBlankLines": true }
        },
        "noExcessiveNestedCallbacks": { "level": "error", "options": { "max": 3 } },
        "noExcessiveNestedTestSuites": "error",
        "noImplicitCoercions": "error",
        "noUselessCatchBinding": "error",
        "noUselessStringConcat": "error",
        "noUselessUndefined": "error",
        "useMaxParams": { "level": "error", "options": { "max": 4 } },
        "useOptionalChain": "error",
        "useWhile": "error"
      },
      "correctness": {
        "noGlobalDirnameFilename": "error",
        "noPrivateImports": "error",
        "noUndeclaredVariables": "error",
        "noUnusedImports": "error",
        "noUnusedVariables": "error",
        "useJsonImportAttributes": "error"
      },
      "nursery": {
        "noExcessiveNestedBlocks": { "level": "error", "options": { "max": 4 } },
        "noFloatingPromises": "error",
        "noMisusedPromises": "error"
      },
      "performance": {
        "noAccumulatingSpread": "error",
        "noBarrelFile": "error",
        "noDelete": "error",
        "noReExportAll": "error",
        "useTopLevelRegex": "error"
      },
      "style": {
        "noCommonJs": "error",
        "noDoneCallback": "error",
        "noEnum": "error",
        "noExcessiveLinesPerFile": {
          "level": "error",
          "options": { "maxLines": 400, "skipBlankLines": true }
        },
        "noExportedImports": "error",
        "noNamespace": "error",
        "noNestedTernary": "error",
        "noNonNullAssertion": "error",
        "noParameterAssign": "error",
        "noProcessEnv": "error",
        "noYodaExpression": "error",
        "useAsConstAssertion": "error",
        "useBlockStatements": "error",
        "useCollapsedElseIf": "error",
        "useCollapsedIf": "error",
        "useConsistentArrayType": "error",
        "useConsistentBuiltinInstantiation": "error",
        "useConsistentTypeDefinitions": "error",
        "useDefaultParameterLast": "error",
        "useFilenamingConvention": "error",
        "useForOf": "error",
        "useImportType": "error",
        "useNamingConvention": { "level": "error", "options": { "strictCase": false } },
        "useNodeAssertStrict": "error",
        "useNodejsImportProtocol": "error",
        "useShorthandAssign": "error",
        "useSingleVarDeclarator": "error",
        "useTemplate": "error",
        "useThrowNewError": "error",
        "useThrowOnlyError": "error",
        "useUnifiedTypeSignatures": "error"
      },
      "suspicious": {
        "noAlert": "error",
        "noConsole": "error",
        "noConstantBinaryExpressions": "error",
        "noDeprecatedImports": "error",
        "noDuplicateDependencies": "error",
        "noDuplicateTestHooks": "error",
        "noEmptyBlockStatements": "error",
        "noEvolvingTypes": "error",
        "noExplicitAny": "error",
        "noExportsInTest": "error",
        "noFocusedTests": "error",
        "noImportCycles": "error",
        "noShadow": "error",
        "noSkippedTests": "error",
        "noUnassignedVariables": "error",
        "noUnusedExpressions": "error",
        "useArraySortCompare": "error",
        "useAwait": "error",
        "useErrorMessage": "error",
        "useGuardForIn": "error",
        "useNumberToFixedDigitsArgument": "error"
      }
    }
  },
  "assist": { "enabled": true, "actions": { "source": { "organizeImports": "on" } } }
}
```

Facts that are easy to get wrong:

- **`domains.types` does not turn on the promise rules.** With `"types": "all"` and no
  `nursery` block, an un-awaited `load();` passes. `noFloatingPromises` and
  `noMisusedPromises` are nursery rules and must be named.
- **Readability limits, loosest setting this profile ships with:** cognitive complexity
  15, 50 lines per function, 400 per file, 4 parameters, blocks 4 deep, callbacks 3
  deep. Tighten per repo; never loosen to make a gate pass. A limit is only worth
  something when it can stop a change: `node-quality-gate` wires that.
- `!!**/.claude` keeps agent hook scripts out: they are tooling, not product code.
- Scope exceptions by path with `overrides`, each one a place where the rule is
  genuinely wrong: `noConsole` and `noProcessEnv` off for `scripts/**` and the one
  config module that reads the environment; `noExcessiveLinesPerFunction` and
  `noExcessiveLinesPerFile` off for `**/*.test.ts`. Anything broader is a downgrade of the profile.
- `useNamingConvention` with defaults rejects snake_case object keys from external
  APIs. Add a `conventions` entry (`"selector": {"kind": "objectLiteralMember"},
  "match": ".*"`) rather than disabling the rule.

## 3. Layer 2 — typed rules via Oxlint

Biome infers types itself and has no rule for unsafe `any` flow or switch
exhaustiveness. Run Oxlint with **only** its type-aware rules so the two linters overlap
only on the two promise rules. Those are checked twice on purpose: Biome's are nursery
rules, Oxlint's use the real type checker.

`npm i -D -E oxlint oxlint-tsgolint` (`oxlint-tsgolint` is the backend `--type-aware`
needs; `tsrs` is the alternative).

```jsonc
// .oxlintrc.json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["typescript"],
  "categories": { "correctness": "off" },
  "ignorePatterns": ["dist", "coverage", ".claude"],
  "rules": {
    "typescript/await-thenable": "error",
    "typescript/no-base-to-string": "error",
    "typescript/no-deprecated": "error",
    "typescript/no-floating-promises": [
      "error",
      {
        "allowForKnownSafeCalls": [
          { "from": "package", "name": ["test", "it", "describe", "suite"], "package": "node:test" }
        ]
      }
    ],
    "typescript/no-misused-promises": "error",
    "typescript/no-unnecessary-condition": "error",
    "typescript/no-unnecessary-type-assertion": "error",
    "typescript/no-unsafe-argument": "error",
    "typescript/no-unsafe-assignment": "error",
    "typescript/no-unsafe-call": "error",
    "typescript/no-unsafe-member-access": "error",
    "typescript/no-unsafe-return": "error",
    "typescript/only-throw-error": "error",
    "typescript/restrict-template-expressions": "error",
    "typescript/switch-exhaustiveness-check": "error"
  }
}
```

- `"categories": { "correctness": "off" }` is what makes this typed-only; without it
  Oxlint's default rules run too and duplicate Biome.
- The `allowForKnownSafeCalls` entry is for `node:test`, whose `test()` returns a
  promise nobody awaits. Drop it when the repo uses another runner.
- Oxlint honours `.gitignore`. A repo without one lints `node_modules` and drowns in
  findings, and Biome refuses to start (`couldn't find an ignore file`) — add the
  ignore file, not a rule downgrade.
- Wider: `typescript/strict-boolean-expressions` and
  `typescript/prefer-nullish-coalescing` are worth adding once the list above is
  clean. List what exists with `npx oxlint --type-aware --rules`.
- Repo already on ESLint: skip Oxlint and use `tseslint.configs.strictTypeChecked`
  plus `@typescript-eslint/switch-exhaustiveness-check` (playbook Section 4; the
  preset does not include that rule) — one tool fewer.

## 4. Compiler floor

Lint cannot replace these; `node-typescript` owns the tsconfig, this is the minimum
the profile assumes.

```jsonc
{
  "compilerOptions": {
    "strict": true,
    "noUncheckedIndexedAccess": true,
    "erasableSyntaxOnly": true
  }
}
```

`erasableSyntaxOnly` makes the compiler itself reject enums, parameter properties and
namespaces that contain runtime code, so those cannot be suppressed away with a lint
comment. Type-only namespaces still compile; `noNamespace` is what bans them.

## 5. Scripts and gate

```jsonc
// package.json (scripts)
{
  "scripts": {
    "lint": "biome ci --error-on-warnings . && oxlint --type-aware --deny-warnings",
    "lint:fix": "biome check --write . && oxlint --type-aware --fix"
  }
}
```

`npm run lint` is the one read-only command CI calls: lint, format check, import order
and typed rules. `biome lint .` alone does **not** check formatting.

Verify: `python3 "${CLAUDE_SKILL_DIR}/scripts/check_lint_setup.py" --strict`.

## 6. Add-ons: React, Tailwind, CSS

Add only what the repo uses.

- **React** — `"domains": { "react": "recommended" }` plus, at `error`:
  `correctness/noChildrenProp`, `noReactPropAssignments`, `noRenderReturnValue`,
  `useHookAtTopLevel`, `useJsxKeyInIterable`, `useUniqueElementIds`;
  `security/noDangerouslySetInnerHtmlWithChildren`; `style/useFragmentSyntax`,
  `useReactFunctionComponents`; `suspicious/noLeakedRender`. In `**/*.tsx` allow
  PascalCase functions through a `useNamingConvention` override.
- **Tailwind** — `nursery/useTailwindSortedClasses` at `error`, assist action
  `noDuplicateClasses`, `"css": { "parser": { "tailwindDirectives": true } }`.
- **CSS** — `style/noValueAtRule`, `suspicious/noUnknownAtRules`.
- **Next.js** — stop; `nextjs-quality` owns that stack.

## 7. ESLint-only parity

For repos that cannot use Biome. Most rules map one-to-one: Biome publishes the
upstream rule for each of its own at https://biomejs.dev/linter/rules-sources/. Start
from `js.configs.recommended` + `tseslint.configs.strictTypeChecked` and add:

| Floor item | ESLint rule |
|---|---|
| Exhaustive switch | `@typescript-eslint/switch-exhaustiveness-check` (not in the preset) |
| Cognitive complexity | `sonarjs/cognitive-complexity` (eslint-plugin-sonarjs) |
| Function and file length | core `max-lines-per-function`, `max-lines` |
| Parameters, nesting | core `max-params`, `max-depth`, `max-nested-callbacks` |
| Naming | `@typescript-eslint/naming-convention`; files: `unicorn/filename-case` |
| Import cycles | `import-x/no-cycle` (eslint-plugin-import-x) |
| Unused imports | `unused-imports/no-unused-imports`, or `@typescript-eslint/no-unused-vars` |
| Barrel files, `export *` | `barrel-files/avoid-barrel-files`, `barrel-files/avoid-re-export-all` |
| No enum | `no-restricted-syntax` with `TSEnumDeclaration` (and `erasableSyntaxOnly`) |
| No `delete` | `no-restricted-syntax` with `UnaryExpression[operator='delete']` |
| `node:assert/strict` | `no-restricted-imports` on `assert` and `node:assert` |
| Import then re-export | `unicorn/prefer-export-from` |
| Unused catch binding | `unicorn/prefer-optional-catch-binding` |
| `for(;;)` → `while` | `sonarjs/prefer-while` |
| Test rules | `@vitest/eslint-plugin` (`no-focused-tests`, `no-disabled-tests`, `no-duplicate-hooks`, `max-nested-describe`) |
| React | `eslint-plugin-react-hooks` (incl. `immutability`), `@eslint-react/eslint-plugin` |
| Tailwind class order | `eslint-plugin-better-tailwindcss` |
| Duplicate dependencies | `eslint-plugin-package-json` (`unique-dependencies`) |
| CSS at-rules | Stylelint (`at-rule-no-unknown`, `at-rule-disallowed-list`) |
| Formatting | Prettier, `eslint-config-prettier` last |

No real equivalent outside Biome: `noShoutyConstants`, `useTopLevelRegex` (only
approximated with `no-restricted-syntax`), and `noPrivateImports` (use
`node-project-lint` boundaries instead). Every row was loaded in a real ESLint 10.17 /
typescript-eslint 8.76 project (Stylelint for the CSS row) on 2026-12-16 and fired on
a planted violation, so the rule names resolve. Rule *behaviour* was not compared
with Biome's case by case: run the result on the codebase before calling it
equivalent.

**Oxlint alone does not reach the floor**: it has no cognitive-complexity rule, no
naming convention, no `no-restricted-syntax`, and nothing for Tailwind, CSS or
`package.json`.

## 8. Adopting on existing code

Land the profile at full strength and baseline the backlog; do not land a weakened
profile.

1. `npx biome check --write .` in its own commit (formatting and safe fixes).
2. Baseline what is left: `npx biome lint --suppress --reason="baseline <date>" .`
   writes a `biome-ignore` with that reason at each remaining finding.
3. Oxlint has no bulk-suppress flag. Enable the typed rules one family at a time
   (promises → `no-unsafe-*` → the rest), fixing as you go.
4. New code is held to the full profile from day one; burn the baseline down by
   searching for the reason string.
