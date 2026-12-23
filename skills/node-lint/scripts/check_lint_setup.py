#!/usr/bin/env python3
"""Sanity-check a repo's lint/format setup for the failure modes that ship broken.

Usage: check_lint_setup.py [--root DIR] [--strict]
ERROR (exit 1): legacy .eslintrc* coexisting with flat config or any config at
all under ESLint v10+, two formatters configured, no lint tool at all.
WARN: scripts not wired, `lint` not gating formatting, formatter conflicts likely.
--strict: also ERROR when the strict-profile floor (references/strict-profile.md)
is missing - complexity limits, the any ban, import hygiene, typed promise rules.
Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

LEGACY = (
    ".eslintrc",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".eslintrc.json",
    ".eslintrc.yml",
    ".eslintrc.yaml",
)
FLAT = (
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.cjs",
    "eslint.config.ts",
    "eslint.config.mts",
    "eslint.config.cts",
)
BIOME = ("biome.json", "biome.jsonc")
OXLINT = (".oxlintrc.json", "oxlint.config.ts")
# The strict floor: Biome rules that must be at "error" (references/strict-profile.md).
BIOME_FLOOR = (
    "noExcessiveCognitiveComplexity",
    "noExcessiveLinesPerFunction",
    "noExcessiveLinesPerFile",
    "useMaxParams",
    "noExcessiveNestedBlocks",
    "noNestedTernary",
    "noExplicitAny",
    "noImportCycles",
    "noUnusedImports",
    "noNonNullAssertion",
)
# Loosest limits the strict profile ships with (strict-profile.md section 2).
BIOME_CEILINGS = (  # (group, rule, option, loosest value)
    ("complexity", "noExcessiveCognitiveComplexity", "maxAllowedComplexity", 15),
    ("complexity", "noExcessiveLinesPerFunction", "maxLines", 50),
    ("complexity", "noExcessiveNestedCallbacks", "max", 3),
    ("complexity", "useMaxParams", "max", 4),
    ("style", "noExcessiveLinesPerFile", "maxLines", 400),
    ("nursery", "noExcessiveNestedBlocks", "max", 4),
)
PROMISE_RULES = ("no-floating-promises", "no-misused-promises")
PRETTIER = (
    ".prettierrc",
    ".prettierrc.json",
    ".prettierrc.json5",
    ".prettierrc.yml",
    ".prettierrc.yaml",
    ".prettierrc.toml",
    ".prettierrc.js",
    ".prettierrc.cjs",
    ".prettierrc.mjs",
    "prettier.config.js",
    "prettier.config.cjs",
    "prettier.config.mjs",
)


def strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments and trailing commas, but never inside strings.

    A regex that deletes `//...` corrupts every `"$schema": "https://..."` line;
    this walks the text once and tracks whether it is inside a JSON string.
    """
    out: list[str] = []
    i, n, in_str = 0, len(text), False
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            out.append(ch)
        elif text.startswith("//", i):
            i = text.find("\n", i)
            if i < 0:
                break
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        else:
            out.append(ch)
        i += 1
    return re.sub(r",\s*([}\]])", r"\1", "".join(out))


def biome_errors(conf: dict) -> set[str]:
    """Names of Biome lint rules configured at level "error" (top-level rules only)."""
    on: set[str] = set()
    for group in ((conf.get("linter") or {}).get("rules") or {}).values():
        if not isinstance(group, dict):
            continue
        for rule, val in group.items():
            level = val.get("level") if isinstance(val, dict) else val
            if level == "error":
                on.add(rule)
    return on


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def gating_commands(scripts: dict, name: str, seen: frozenset[str] = frozenset()) -> list[str]:
    """The commands whose failure fails `npm run <name>`, scripts it calls included.

    A later `||`, `;` or `|` hands the exit code away (`oxlint || true`).
    """
    parts = [p.strip() for p in re.split(r"(&&|\|\||[;|])", str(scripts.get(name, "")))]
    out: list[str] = []
    for i in range(0, len(parts), 2):
        if any(op != "&&" for op in parts[i + 1 :: 2]):
            continue
        alias = re.match(r"(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?([\w:.-]+)", parts[i])
        if alias and alias.group(1) in scripts and alias.group(1) not in seen | {name}:
            out += gating_commands(scripts, alias.group(1), seen | {name})
        elif parts[i]:
            out.append(parts[i])
    return out


def strip_comments(text: str) -> str:
    """JS/JSONC without comments; a `//` or a glob inside a string stays."""
    return re.sub(
        r"""("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|/\*.*?\*/|//[^\n]*""",
        lambda m: m.group(1) or "",
        text,
        flags=re.S,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--strict", action="store_true", help="require the strict-profile floor")
    args = ap.parse_args()
    root = args.root.resolve()
    errors = 0

    def report(level: str, msg: str) -> None:
        nonlocal errors
        if level == "ERROR":
            errors += 1
        print(f"{level}: {msg}")

    legacy = [n for n in LEGACY if (root / n).exists()]
    flat = [n for n in FLAT if (root / n).exists()]
    biome = [n for n in BIOME if (root / n).exists()]
    oxlint = [n for n in OXLINT if (root / n).exists()]
    prettier = [n for n in PRETTIER if (root / n).exists()]

    pkg = {}
    pkg_path = root / "package.json"
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            report("ERROR", "package.json is not valid JSON")
    if "prettier" in pkg:
        prettier.append("package.json#prettier")

    if legacy and flat:
        report(
            "ERROR",
            f"legacy eslintrc ({', '.join(legacy)}) coexists with flat config "
            f"({', '.join(flat)}) - modern ESLint loads only flat; delete the legacy files",
        )
    elif legacy:
        report(
            "ERROR",
            f"only legacy eslintrc found ({', '.join(legacy)}) - ESLint v10+ does not load it; "
            "migrate to flat config",
        )
    if biome and (flat or legacy):
        report(
            "WARN",
            "both Biome and ESLint configured - deliberate split setups are fine, "
            "accidental overlap is not; confirm each tool's scope is disjoint",
        )
    biome_formats = False
    biome_conf: dict = {}
    if biome:
        raw = (root / biome[0]).read_text(encoding="utf-8", errors="replace")
        try:
            biome_conf = json.loads(strip_jsonc(raw))
            biome_formats = (biome_conf.get("formatter") or {}).get("enabled", True)
        except (json.JSONDecodeError, OSError):
            # Fail closed: if we cannot parse it, assume the formatter is on.
            biome_formats = True
            report("WARN", f"{biome[0]} could not be parsed - assuming its formatter is enabled")
    if biome_formats and prettier:
        report(
            "ERROR",
            f"two formatters configured (Biome formatter + {', '.join(prettier)}) - pick one",
        )

    if not (biome or flat or legacy or oxlint):
        report("ERROR", "no lint tool configured (no biome.json, eslint or oxlint config)")

    scripts = pkg.get("scripts", {}) if isinstance(pkg, dict) else {}
    joined = " ".join(str(v) for v in scripts.values())
    lint_cmd = str(scripts.get("lint", ""))
    if (biome or flat or oxlint) and "lint" not in scripts:
        report("WARN", "no `lint` script in package.json - CI and contributors need one command")
    elif biome_formats and not re.search(r"biome (ci|check)\b", lint_cmd):
        report(
            "WARN",
            "`lint` script does not run `biome ci`/`biome check` - `biome lint` never fails "
            "on formatting or import order, so CI calling `npm run lint` lets them through",
        )
    elif flat and prettier and "prettier" not in lint_cmd:
        report("WARN", "`lint` script does not run `prettier --check` - formatting is not gated")
    if oxlint and "oxlint" not in joined:
        report("WARN", "Oxlint configured but no script runs it")
    dev = pkg.get("devDependencies", {}) if isinstance(pkg, dict) else {}
    # Prettier runs on defaults with no config file, so a bare dependency counts.
    if "prettier" in dev and not prettier:
        if biome_formats:
            report(
                "WARN",
                "Biome formats and `prettier` is a devDependency - confirm Prettier only "
                "handles files Biome does not, or remove it",
            )
        elif flat and "prettier" not in lint_cmd:
            report("WARN", "`prettier` is installed but `lint` does not run `prettier --check`")
    oxlint_text = " ".join(read(root / n) for n in oxlint)
    gate = " && ".join(gating_commands(scripts, "lint"))
    type_aware = bool(re.search(r"(?<![\w.-])oxlint(?![\w-])", gate)) and (
        "--type-aware" in gate
        or bool(re.search(r"""["']?typeAware["']?\s*:\s*true""", oxlint_text))
    )
    runs_eslint = bool(re.search(r"(?<![\w./-])eslint(?![\w-])", gate))
    if (type_aware or "--type-aware" in joined) and not {"oxlint-tsgolint", "tsrs"} & set(dev):
        report(
            "WARN", "Oxlint type-aware rules need `oxlint-tsgolint` or `tsrs` in devDependencies"
        )
    if flat and prettier and "format" not in scripts:
        report("WARN", "Prettier configured but no `format` script wired")
    if flat and not re.search(r"--max-warnings[= ]0\b", lint_cmd):
        report(
            "WARN",
            "the `lint` script does not run ESLint with --max-warnings=0 - warnings will rot",
        )

    if args.strict:
        on = biome_errors(biome_conf)
        eslint_text = strip_comments(" ".join(read(root / n) for n in flat))
        # `disableTypeChecked` is the opposite of the presets that end in the same word.
        eslint_typed = runs_eslint and bool(
            re.search(r"\b(?:strict|recommended)TypeChecked\b", eslint_text)
        )
        eslint_switch = runs_eslint and bool(
            re.search(
                r"""switch-exhaustiveness-check["']\s*:\s*\[?\s*(["']error["']|2\b)""", eslint_text
            )
        )
        if biome and (biome_conf.get("linter") or {}).get("enabled") is False:
            report("ERROR", "strict: Biome's linter is disabled (linter.enabled = false)")
        elif biome:
            rules = (biome_conf.get("linter") or {}).get("rules") or {}
            for group, rule, key, ceiling in BIOME_CEILINGS:
                val = (rules.get(group) or {}).get(rule)
                got = (val.get("options") or {}).get(key) if isinstance(val, dict) else None
                if isinstance(got, (int, float)) and got > ceiling:
                    report(
                        "ERROR",
                        f"strict: {rule} {key} = {got} is looser than the profile's {ceiling}",
                    )
            for rule in BIOME_FLOOR:
                if rule not in on:
                    report("ERROR", f"strict: Biome rule {rule} is not set to error")
        elif not flat:
            report(
                "ERROR",
                "strict: needs Biome or ESLint - Oxlint alone has no cognitive-complexity "
                "or naming rules (strict-profile.md section 7)",
            )
        else:
            if "strictTypeChecked" not in eslint_text:
                report("ERROR", "strict: ESLint config does not use strictTypeChecked")
            for rule in (
                "cognitive-complexity",
                "max-lines-per-function",
                "switch-exhaustiveness-check",  # not part of strictTypeChecked
                "no-cycle",  # import-x/no-cycle; unused imports come with the preset
            ):
                active = re.search(
                    rf"""{rule}["']\s*:\s*\[?\s*(["']error["']|2\b)""",
                    eslint_text,
                )
                if not active:
                    report("ERROR", f"strict: ESLint config does not set {rule} to error")
        # Typed promise rules: Biome nursery, Oxlint --type-aware, or typescript-eslint.
        typed = (
            {"noFloatingPromises", "noMisusedPromises"} <= on
            or eslint_typed
            or (
                all(re.search(rf'{r}"\s*:\s*"error"', oxlint_text) for r in PROMISE_RULES)
                and type_aware
            )
        )
        if not typed:
            report(
                "ERROR",
                "strict: floating/misused promise rules are not enforced - Biome's types "
                "domain does not enable them; name them in nursery or add a typed layer",
            )
        # Biome has no rule for either, so a Biome-only setup is not the strict profile.
        # On the ESLint path both were checked above.
        for rule in ("no-unsafe-assignment", "switch-exhaustiveness-check"):
            on_oxlint = type_aware and re.search(
                rf"""{rule}["']\s*:\s*["']error["']""", oxlint_text
            )
            on_eslint = eslint_switch if rule.startswith("switch") else eslint_typed
            if not (on_oxlint or on_eslint):
                report(
                    "ERROR",
                    f"strict: {rule} is not enforced - Biome has no equivalent; add the Oxlint "
                    "typed layer (strict-profile.md section 3) to the `lint` script",
                )

    for name, ok in (
        ("biome", bool(biome)),
        ("oxlint", bool(oxlint)),
        ("eslint flat", bool(flat)),
        ("prettier", bool(prettier)),
    ):
        if ok:
            print(f"INFO: {name} config present")
    print(f"{'FAIL' if errors else 'OK'}: {errors} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
