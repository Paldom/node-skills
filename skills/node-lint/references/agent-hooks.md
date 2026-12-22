# Agent hooks — lint feedback inside Claude Code

Two hooks that make the lint gate part of the agent loop instead of something CI
reports ten minutes later. Use them when the user asks for lint-on-edit, a stop gate,
or "make the agent keep the linter green". Both scripts are in `assets/hooks/`, use
only Node built-ins and the linters already in the project's `node_modules/.bin`, and
were run against Biome 2.6.11 and Claude Code's hook contract as documented on
2026-12-16 (https://code.claude.com/docs/en/hooks).

| Hook | Event | What it does |
|---|---|---|
| `lint_edited_file.mjs` | `PostToolUse` on `Edit\|Write` | Runs Biome / ESLint / Prettier (or untyped Oxlint) on the one file just written, read-only. Exit 2 feeds findings back to the agent |
| `stop_verify.mjs` | `Stop` | Runs the `lint` and `typecheck` package scripts. Exit 2 keeps the agent working; one retry, then a visible "NOT verified" release |

## Install

Copy both files to `.claude/hooks/` in the project and add to `.claude/settings.json`
(merge with existing hooks, do not overwrite):

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "node",
            "args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/lint_edited_file.mjs"],
            "timeout": 30
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "node",
            "args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/stop_verify.mjs"],
            "timeout": 240
          }
        ]
      }
    ]
  }
}
```

`command` + `args` is the exec form: no shell, so paths with spaces work. Windows is
untested: npm installs `.cmd` shims there, which cannot be started without a shell, so
the edit hook skips and the Stop hook reports "NOT verified".
On a Claude Code too old for `args`, use the shell form
`"command": "node \"$CLAUDE_PROJECT_DIR/.claude/hooks/lint_edited_file.mjs\""`.

## Rules these scripts follow (keep them when editing)

- **Report, never rewrite, on edit.** A fix applied under the agent makes its next
  `Edit` fail on a stale file. Fixing is `npm run lint:fix`, run by the agent.
- **One file, local binaries, no `npx`.** The edit hook is in the hot path; a download
  or a whole-project run there costs every tool call.
- **Typed rules wait for Stop.** `oxlint --type-aware`, `tsc --noEmit` and
  `lint:project` need the whole program. Never run `tsc <one-file>` as a check: it
  ignores the tsconfig.
- **Green is not fixed.** Neither hook can tell a repaired bug from a silenced finding.
  Add a fast test script to `SCRIPTS` in `stop_verify.mjs` when the repo has one.
- **A tool that cannot run is not a finding, and not a pass.** Missing binary → skip on
  edit; timeout → a visible "NOT verified", on edit and on Stop. Biome's `project` and
  `types` domains scan the whole project even for one file: on a large repository give
  the edit hook more time or accept that only Stop checks. Only a non-zero exit from the linter blocks.
- **Stop must terminate.** `stop_hook_active` means the agent already had a fix
  round; the script releases with `systemMessage` instead of looping. Claude Code's
  own cap of 8 consecutive blocks resets whenever the agent calls a tool, so it is
  not a substitute.
- **Budget under the timeout.** A hook that hits the settings `timeout` is treated
  as a pass; the scripts keep their own deadline below it.
- `Edit|Write` does not fire for shell-driven edits (`sed -i`, codegen). The Stop gate
  and CI catch those.

## Verify

```bash
echo '{"tool_input":{"file_path":"src/index.ts"}}' | node .claude/hooks/lint_edited_file.mjs; echo "exit $?"
echo '{"stop_hook_active":false}' | node .claude/hooks/stop_verify.mjs; echo "exit $?"
```

Exit 0 on clean code, exit 2 with the linter's output after planting a violation.
CI remains the authority; the hooks only shorten the loop.
