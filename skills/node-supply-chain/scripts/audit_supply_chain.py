#!/usr/bin/env python3
"""Deterministic npm supply-chain audit of a repository.

Usage: audit_supply_chain.py [--root DIR]
ERROR (exit 1): no lockfile, bare `npm install`/`pnpm install`/`yarn`/`bun install`
(non-frozen) in CI, blanket auto-merge of bot PRs detected in workflows. WARN: Dependabot
missing/without cooldown or groups, no install-script policy for the repo's
package manager (pnpm >= 10 and npm >= 12 block dependency scripts by default), unpinned third-party actions (detail via node-ci's checker).
Stdlib only; line-based heuristics - it flags, humans/agents disposition.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

LOCKFILES = {
    "package-lock.json": "npm",
    "pnpm-lock.yaml": "pnpm",
    "yarn.lock": "yarn",
    "bun.lockb": "bun",
    "bun.lock": "bun",
}
# Bare installs: `npm install`/`npm i`/pnpm/yarn/bun install (and `yarn` alone) without
# a frozen flag, or with the frozen flag explicitly disabled (=false). Global tool installs
# (-g/--global) are not lockfile installs and are ignored here.
BARE_INSTALL_RE = re.compile(
    r"(\b(npm|pnpm|bun)\s+(install|i)\b|\byarn\s+install\b|^yarn(?=\s*$|\s+--(?!version|help)))"
    r"(?![^\n]*(-g\b|--global\b))"
    r"(?![^\n]*((--frozen-lockfile|--immutable)(?!=false)|--ci\b))"
)
FROZEN_DISABLED_RE = re.compile(r"--(frozen-lockfile|immutable)=false")
AUTOMERGE_RE = re.compile(r"gh\s+pr\s+merge[^\n]*--auto|automerge:\s*true|auto-merge", re.I)
DEPENDABOT_ACTOR_RE = re.compile(r"dependabot|renovate", re.I)


def without_comments(text: str) -> str:
    """The text with YAML/shell comments blanked, line numbers kept."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", ln) for ln in text.splitlines())


def locked_actions(wf_dir: Path) -> set[tuple[str, str]]:
    """(workflow file name, lowercased reference) pairs from `gh actions-lock`'s actions.lock."""
    lock = wf_dir / "actions.lock"
    text = lock.read_text(encoding="utf-8", errors="replace") if lock.is_file() else ""
    out, section, name = set(), "", ""
    for ln in text.splitlines():
        if re.match(r"\S", ln):
            section = ln.split(":")[0]
        elif section == "workflows":
            workflow = re.match(r"""\s+["']?\.github/workflows/([^"':]+)["']?:""", ln)
            ref = re.match(r"""\s+-\s*["']?([^"'\s]+)""", ln)
            if workflow:
                name = workflow.group(1)
            elif ref:
                out.add((name, ref.group(1).lower()))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    root = ap.parse_args().root.resolve()
    errors = 0

    def report(level: str, msg: str) -> None:
        nonlocal errors
        if level == "ERROR":
            errors += 1
        print(f"{level}: {msg}")

    # 1. Lockfile + package manager
    found = {n: pm for n, pm in LOCKFILES.items() if (root / n).is_file()}
    if not found:
        report("ERROR", "no lockfile committed - installs are unpinned")
        pm = None
    else:
        pm = next(iter(found.values()))
        print(f"INFO: lockfile(s): {', '.join(found)} (package manager: {pm})")
        if len(found) > 1:
            report("WARN", "multiple lockfiles - pick one package manager and delete the rest")

    # 2. CI install commands
    wf_dir = root / ".github" / "workflows"
    wf_files = sorted(wf_dir.glob("*.y*ml")) if wf_dir.is_dir() else []
    for f in wf_files:
        # Comments are not policy: "# never auto-merge bot PRs" must not trip this.
        code = without_comments(f.read_text(encoding="utf-8", errors="replace"))
        rel = f.relative_to(root)
        for i, ln in enumerate(code.splitlines(), 1):
            if re.match(r"\s*(-\s+)?name\s*:", ln):
                continue  # a step called "npm install" installs nothing
            # judge each command in the line, not the line: `npm ci && npm install x` is still a bare install
            command = re.sub(r"""^\s*(-\s+)?(run\s*:\s*)?["']?""", "", ln)
            segs = [s.strip() for s in re.split(r"&&|\|\||;", command) if "npm ci" not in s]
            if any(BARE_INSTALL_RE.search(s) or FROZEN_DISABLED_RE.search(s) for s in segs):
                report(
                    "ERROR",
                    f"{rel}:{i}: non-frozen install in CI ({ln.strip()[:80]}) - "
                    "use npm ci / pnpm install --frozen-lockfile / yarn --immutable / bun ci",
                )
        if AUTOMERGE_RE.search(code) and DEPENDABOT_ACTOR_RE.search(code):
            report(
                "ERROR",
                f"{rel}: bot-PR auto-merge detected - bot PRs need the same CI+review gate as humans",
            )

    # 3. Dependabot config
    dep = root / ".github" / "dependabot.yml"
    if not dep.is_file():
        report("WARN", "no .github/dependabot.yml - no automated dependency updates")
    else:
        text = without_comments(dep.read_text(encoding="utf-8", errors="replace"))
        if "cooldown" not in text:
            report(
                "WARN",
                "dependabot.yml sets no cooldown - github.com applies a 3-day default to version "
                "updates (since 2026-07-14; GHES depends on version) - write the window you mean "
                "(note: cooldown never covers transitive npm deps; security PRs bypass it)",
            )
        if "groups" not in text:
            report("WARN", "dependabot.yml has no groups - expect PR noise")
        if "github-actions" not in text:
            report("WARN", "dependabot.yml does not cover the github-actions ecosystem")

    # 4. Install-script policy for the actual package manager
    pkg_path = root / "package.json"
    pkg = {}
    if pkg_path.is_file():
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            report("ERROR", "package.json is not valid JSON")
    if pm == "pnpm":
        # pnpm >= 10 blocks dependency build scripts by default (strictDepBuilds, on
        # by default since 11, fails the install on unreviewed ones). The allowlist is
        # `allowBuilds` in pnpm-workspace.yaml (pnpm >= 10.26, the only form on 11+) or, on
        # pnpm 10, also `onlyBuiltDependencies` and package.json#pnpm.
        pnpm_cfg = pkg.get("pnpm") or {}
        ws = root / "pnpm-workspace.yaml"
        ws_text = (
            without_comments(ws.read_text(encoding="utf-8", errors="replace"))
            if ws.is_file()
            else ""
        )
        joined_cfg = json.dumps(pnpm_cfg) + ws_text
        pinned = re.match(r"pnpm@(\d+)", str(pkg.get("packageManager", "")))
        allowlist = re.search(r"allowBuilds|onlyBuiltDependencies", joined_cfg)
        if re.search(r"dangerouslyAllowAllBuilds\W+true", joined_cfg):
            report(
                "ERROR",
                "pnpm dangerouslyAllowAllBuilds is set - every dependency build script runs "
                "unreviewed; replace it with an explicit allowBuilds list",
            )
        elif re.search(r"strictDepBuilds\W+false", joined_cfg):
            report(
                "WARN",
                "pnpm strictDepBuilds: false - unreviewed build scripts only warn instead of "
                "failing the install; set it to true (the default since pnpm 11)",
            )
        elif allowlist and "allowBuilds" not in ws_text and pinned and int(pinned[1]) >= 11:
            report(
                "WARN",
                "this build allowlist is ignored on pnpm >= 11 (onlyBuiltDependencies was removed, "
                "package.json#pnpm is no longer read) - move it to allowBuilds in pnpm-workspace.yaml",
            )
        elif not allowlist:
            print(
                "INFO: pnpm with no build allowlist - pnpm >= 10 blocks dependency scripts by "
                "default, so nothing runs; if a dependency genuinely needs its build script, add "
                "it to allowBuilds in pnpm-workspace.yaml"
            )
    elif pm == "npm":
        # npm >= 12 (GA 2026-07-08) blocks dependency scripts unless listed in
        # package.json#allowScripts (written by `npm approve-scripts`); npm 11 runs them
        # unless .npmrc sets ignore-scripts=true.
        npmrc = (
            (root / ".npmrc").read_text(encoding="utf-8", errors="replace")
            if (root / ".npmrc").is_file()
            else ""
        )
        if "allowScripts" in pkg:
            print("INFO: npm allowScripts allowlist present (npm >= 12 policy)")
            if re.search(r"^\s*ignore-scripts\s*=\s*true", npmrc, re.M):
                report(
                    "WARN",
                    ".npmrc ignore-scripts=true overrides package.json#allowScripts - every "
                    "approval is silently voided; drop the legacy line on npm >= 12",
                )
            if "strict-allow-scripts" not in npmrc:
                print(
                    "INFO: strict-allow-scripts is off (npm default) - unapproved install scripts "
                    "are skipped with a warning and `npm ci` still succeeds; set "
                    "strict-allow-scripts=true in CI's .npmrc to fail instead"
                )
        elif re.search(r"^\s*ignore-scripts\s*=\s*false", npmrc, re.M):
            report(
                "WARN",
                ".npmrc explicitly sets ignore-scripts=false - lifecycle scripts run; "
                "make this a deliberate, documented choice",
            )
        elif "ignore-scripts" not in npmrc:
            report(
                "WARN",
                "npm without an install-script policy: on npm >= 12 run `npm approve-scripts` "
                "and commit package.json#allowScripts; on npm 11 set ignore-scripts=true in "
                ".npmrc (or upgrade)",
            )
    elif pm == "yarn":
        yarnrc = (
            (root / ".yarnrc.yml").read_text(encoding="utf-8", errors="replace")
            if (root / ".yarnrc.yml").is_file()
            else ""
        )
        if re.search(r"^\s*enableScripts:\s*true", yarnrc, re.M):
            report(
                "WARN",
                ".yarnrc.yml explicitly sets enableScripts: true - install scripts run; "
                "make this a deliberate, documented choice",
            )
        elif "enableScripts" not in yarnrc:
            report("WARN", "yarn without enableScripts policy in .yarnrc.yml")

    # 5. Unpinned third-party actions (summary; detail lives in node-ci's checker)
    unpinned = 0
    locked = locked_actions(wf_dir)
    for f in wf_files:
        for ln in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"""^\s*-?\s*uses:\s*["']?([^\s#"']+)""", ln)
            if (
                m
                and not m.group(1).startswith(("actions/", "github/", "./", "$/", "docker://"))
                and not re.search(r"@[0-9a-f]{40}$", m.group(1))
                and (f.name, m.group(1).lower()) not in locked
            ):
                unpinned += 1
    if unpinned:
        report(
            "WARN",
            f"{unpinned} third-party action reference(s) neither SHA-pinned nor in actions.lock "
            "(run node-ci's check_workflows.py for locations)",
        )

    print(f"{'FAIL' if errors else 'OK'}: {errors} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
