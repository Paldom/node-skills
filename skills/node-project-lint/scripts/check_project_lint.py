#!/usr/bin/env python3
"""Check that project-level lint (Knip, dependency-cruiser) is pinned, configured and wired.

Usage: check_project_lint.py [--root DIR]
ERROR (exit 1): no project-level check at all; dependency-cruiser configured next
to TypeScript 7.0.x (it cruises zero modules and reports success); Knip installed
with no script running it.
WARN: unpinned tools, no entry points in the Knip config. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

KNIP = ("knip.json", "knip.jsonc", ".knip.json", ".knip.jsonc", "knip.ts", "knip.config.ts")
DEPCRUISE = (
    ".dependency-cruiser.cjs",
    ".dependency-cruiser.js",
    ".dependency-cruiser.mjs",
    ".dependency-cruiser.json",
)
# The tool in command position (`knip`, `npx knip`, `npm exec -- knip`), not `echo knip`.
RUNNER = r"(?:\w+=\S*\s+)*(?:(?:npx|bunx|npm|pnpm|yarn|bun)\s+(?:(?:exec|x|dlx|--yes|-y|--)\s+)*)?"
KNIP_CMD_RE = re.compile(RUNNER + r"knip(?![\w-])")
DEPCRUISE_CMD_RE = re.compile(RUNNER + r"(?:depcruise|dependency-cruise)(?![\w-])")
BOUNDARY_RULES = ("noRestrictedImports", "no-restricted-imports", "no-cycle", "noImportCycles")
LINT_CONFIGS = ("biome.json", "biome.jsonc", "eslint.config.js", "eslint.config.mjs")
LINT_CONFIGS += ("eslint.config.ts",)


ALIAS_RE = re.compile(r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?([\w:.-]+)(.*)$")


def commands(scripts: dict, tool: re.Pattern[str]) -> tuple[list[str], list[str]]:
    """(every command that runs the tool, those of them whose failure fails the script).

    Read per segment, so `eslint --fix && knip` is not `knip --fix`. A later `||`, `;` or
    `|` hands the exit code away for everything before it (`knip && x || true`), except
    `|| exit 1`. `npm run knip` is followed to the script it names.
    """
    runs: list[str] = []
    gates: list[str] = []

    def walk(script: str, gating: bool, seen: frozenset[str]) -> None:
        parts = [p.strip() for p in re.split(r"(&&|\|\||[;|])", script)]
        for i in range(0, len(parts), 2):
            later = zip(parts[i + 1 :: 2], parts[i + 2 :: 2], strict=False)
            passes_on = all(
                op == "&&" or (op == "||" and re.match(r"exit\s+[1-9]", then)) for op, then in later
            )
            alias = ALIAS_RE.match(parts[i])
            if alias and alias.group(1) in scripts and alias.group(1) not in seen:
                name, extra = alias.groups()  # a script wins over a binary of the same name
                walk(str(scripts[name]) + extra, gating and passes_on, seen | {name})
            elif tool.match(parts[i]):
                runs.append(parts[i])
                gates.extend([parts[i]] if gating and passes_on else [])

    # `lint:project` is the script CI calls; judge that one when it exists.
    entry = "lint:project"
    if entry in scripts:
        walk(str(scripts[entry]), True, frozenset({entry}))
    else:
        for name, script in scripts.items():
            walk(str(script), True, frozenset({name}))
    return runs, gates


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    root = ap.parse_args().root.resolve()
    errors = 0

    def report(level: str, msg: str) -> None:
        nonlocal errors
        errors += level == "ERROR"
        print(f"{level}: {msg}")

    try:
        pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print("ERROR: package.json missing or not valid JSON")
        return 1

    dev = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    scripts = pkg.get("scripts") or {}
    knip_conf = [n for n in KNIP if (root / n).exists()]
    has_knip = "knip" in dev or bool(knip_conf) or "knip" in pkg
    has_depcruise = "dependency-cruiser" in dev or any((root / n).exists() for n in DEPCRUISE)
    lint_text = " ".join(
        (root / n).read_text(encoding="utf-8", errors="replace")
        for n in LINT_CONFIGS
        if (root / n).is_file()
    )
    # Commented-out rules do not count; a glob (`"**/*.ts"`) or a URL in a string stays.
    lint_text = re.sub(
        r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|/\*.*?\*/|//[^\n]*""",
        lambda m: m.group(1) or "",
        lint_text,
        flags=re.S,
    )
    # A rule switched "off" (or only mentioned) is not a check.
    has_linter_rules = any(
        re.search(
            rf"""{re.escape(r)}["']?\s*:\s*(\[\s*)?(\{{[^}}]*"level"\s*:\s*)?(["'](error|warn)["']|[12]\b)""",
            lint_text,
        )
        for r in BOUNDARY_RULES
    )

    if not (has_knip or has_depcruise or has_linter_rules):
        report("ERROR", "no project-level check found (Knip, dependency-cruiser, or import rules)")

    for tool, present in (("knip", has_knip), ("dependency-cruiser", has_depcruise)):
        spec = str(dev.get(tool, ""))
        if present and tool not in dev:
            report("WARN", f"{tool} is configured but not in devDependencies")
        elif spec and not re.fullmatch(r"\d+\.\d+\.\d+", spec):
            report("WARN", f"{tool} is not pinned exactly ({spec}) - findings shift between minors")

    if has_knip:
        runs, gates = commands(scripts, KNIP_CMD_RE)
        if not runs:
            report(
                "ERROR",
                "Knip is installed but `lint:project` (or any script, without one) never runs it",
            )
        elif all(re.search(r"--no-exit-code|--fix\b", c) for c in gates):
            report(
                "ERROR",
                "no Knip script can fail CI - each uses --no-exit-code or --fix, or hands its "
                "exit code away (`knip || true`)",
            )
        conf_text = " ".join(
            (root / n).read_text(encoding="utf-8", errors="replace") for n in knip_conf
        )
        production = any(re.search(r"--production|--strict", c) for c in gates)
        if production and not re.search(r"""!["']""", conf_text + json.dumps(pkg.get("knip", {}))):
            report(
                "WARN",
                "a production Knip run with no pattern ending in `!` sees only what plugins and "
                "the `start` script supply - possibly no source file (`npx knip --production --debug`)",
            )
        if "entry" not in conf_text and "entry" not in json.dumps(pkg.get("knip", {})):
            report("WARN", "Knip config names no `entry` - confirm the defaults find every entry")

    if has_depcruise:
        # The installed version decides, not the declared range.
        try:
            ts_pkg = (root / "node_modules" / "typescript" / "package.json").read_text("utf-8")
            ts = str(json.loads(ts_pkg).get("version", ""))
        except (OSError, json.JSONDecodeError):
            ts = ""
            if "typescript" in dev:
                report(
                    "WARN",
                    "typescript is not installed - cannot check it against dependency-cruiser",
                )
        if ts.startswith("7.0."):
            report(
                "ERROR",
                f"dependency-cruiser cannot read TypeScript with typescript {ts} installed "
                "(needs <7.0.0 or >=7.1.0): it cruises 0 modules and reports success",
            )
        runs, gates = commands(scripts, DEPCRUISE_CMD_RE)
        if not runs:
            report(
                "ERROR",
                "dependency-cruiser is installed but `lint:project` (or any script, without one) never runs it",
            )
        elif not gates:
            report("ERROR", "no dependency-cruiser script can fail CI - its exit code is discarded")

    print(f"{'FAIL' if errors else 'OK'}: {errors} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
