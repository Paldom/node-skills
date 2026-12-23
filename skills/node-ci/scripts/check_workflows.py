#!/usr/bin/env python3
"""Static audit of GitHub Actions workflows for Node-CI hygiene.

Usage: check_workflows.py [--root DIR] [--require-merge-group]
ERROR (exit 1): third-party action neither SHA-pinned nor in `actions.lock`, official
action on a mutable branch ref (@main/@master), EOL Node versions (incl. matrix
lists), missing or write-all top-level permissions, aggregator result-check that
ignores cancelled/skipped. WARN: missing merge_group (ERROR with --require-merge-group,
for repos using merge queues), missing timeout/concurrency. Line-based (stdlib
only) - it flags, humans/agents fix. EOL list is version-gated: update when
Node lines change status.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# Verify against https://nodejs.org/en/about/previous-releases when editing.
# Odd majors up to 25 were never LTS (25 → EOL 2026-06-01). From 27 on every major is.
EOL_NODE = {*range(22), 23, 25}
OFFICIAL_PREFIXES = ("actions/", "github/")
USES_RE = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)(\s*#.*)?$")
SHA_RE = re.compile(r"@[0-9a-f]{40}$")
MAJOR_TAG_RE = re.compile(r"@v\d+(\.\d+){0,2}$")
# `node: 22`, `node-version: [ '20.x', 22 ]` (also over several lines) or a block list.
NODE_VALUE_RE = re.compile(
    r"""(?mi)(?:^[ \t]*(?:-[ \t]+)?|[{,][ \t]*)["']?node(?:[-_]?versions?)?["']?:[ \t]*"""
    r"""(\[[^\]]*\]|[^\s,}][^\n,}]*|(?:\n[ \t]*-[ \t][^\n:]*)+)"""
)


def eol_node(live: str) -> list[int]:
    """EOL majors a (comment-free) workflow asks for. `>=18` resolves to a current line."""
    values = " ".join(NODE_VALUE_RE.findall(live))
    values = re.sub(r">=?\s*v?[\d.]+", "", values)
    majors = re.findall(r"(?<![\w.])v?(\d+)(?:\.[\dx*]+)*", values)
    return sorted({int(m) for m in majors} & EOL_NODE)


def locked_actions(wf_dir: Path) -> dict[str, set[str]]:
    """Workflow file name -> the (lowercased) references `gh actions-lock` pinned for it."""
    lock = wf_dir / "actions.lock"
    text = lock.read_text(encoding="utf-8", errors="replace") if lock.is_file() else ""
    out: dict[str, set[str]] = {}
    section, refs = "", None
    for ln in text.splitlines():
        if re.match(r"\S", ln):
            section = ln.split(":")[0]
        elif section == "workflows":
            name = re.match(r"""\s+["']?\.github/workflows/([^"':]+)["']?:""", ln)
            ref = re.match(r"""\s+-\s*["']?([^"'\s]+)""", ln)
            if name:
                refs = out.setdefault(name.group(1), set())
            elif ref and refs is not None:
                refs.add(ref.group(1).lower())
    return out


def job_blocks(text: str) -> list[tuple[str, list[str], list[str]]]:
    """(job name, its own key lines, all its lines) for each job under `jobs:`."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    indent = lambda ln: len(ln) - len(ln.lstrip())  # noqa: E731 - tiny local helper
    try:
        start = next(i for i, ln in enumerate(lines) if re.match(r"jobs:\s*(#.*)?$", ln))
    except StopIteration:
        return []
    jobs: list[tuple[str, list[str]]] = []
    job_indent = None
    for ln in lines[start + 1 :]:
        ind = indent(ln)
        if ind == 0:
            break
        if job_indent is None:
            job_indent = ind
        if ind == job_indent:
            jobs.append((ln.strip().rstrip(":").strip("\"'"), []))
        elif jobs:
            jobs[-1][1].append(ln)
    out = []
    for name, body in jobs:
        key_indent = min((indent(ln) for ln in body), default=0)
        out.append((name, [ln for ln in body if indent(ln) == key_indent], body))
    return out


def props_with_values(body: list[str]) -> list[str]:
    """The job's own keys, each followed by its deeper lines, without `steps:`."""
    own = min((len(ln) - len(ln.lstrip()) for ln in body), default=0)
    out, keep = [], False
    for ln in body:
        if len(ln) - len(ln.lstrip()) == own and not ln.lstrip().startswith("- "):
            keep = not re.match(r"\s*steps\s*:", ln)
        if keep:
            out.append(ln)
    return out


FOLDED_RE = re.compile(r"\s*(?:-\s*)?(needs|if)\s*:\s*(.*)$")


def fold(body: list[str]) -> list[str]:
    """`needs:` and `if:` values that span lines, joined onto the key's line.

    Covers a block list, a flow list over several lines and `if: >-`. Nothing else is
    touched: a `run: |` script keeps its lines.
    """
    out: list[str] = []
    i = 0
    while i < len(body):
        ln = body[i]
        i += 1
        m = FOLDED_RE.match(ln)
        if m:
            ln = re.sub(r"\s#.*$", "", ln)
            value = re.sub(r"(^|\s)#.*$", "", m.group(2)).strip()
            opened = value.startswith("[") and "]" not in value
            if value in ("", ">", ">-", ">+", "|", "|-", "|+") or opened:
                depth = len(ln) - len(ln.lstrip())
                while i < len(body):
                    item = body[i]
                    own = len(item) - len(item.lstrip())
                    # A block list may sit at the key's own indent.
                    if own < depth or (own == depth and not re.match(r"\s*(-\s|\])", item)):
                        break
                    if own == depth and m.group(1) == "if":
                        break
                    ln += " " + re.sub(r"\s#.*$", "", item).strip()
                    i += 1
        out.append(ln)
    return out


def needed_jobs(body: list[str]) -> list[str]:
    """The job names in this (folded) job's `needs:`."""
    for ln in body:
        m = re.match(r"\s*needs\s*:\s*([^#]*)", ln)
        if m:
            return re.findall(r"[A-Za-z_][\w-]*", m.group(1))
    return []


def steps_of(body: list[str]) -> list[list[str]]:
    """The job's steps, each as its own lines."""
    start = next((i for i, ln in enumerate(body) if re.match(r"\s*steps\s*:", ln)), len(body))
    steps: list[list[str]] = []
    dash = None
    for ln in body[start + 1 :]:
        depth = len(ln) - len(ln.lstrip())
        if ln.lstrip().startswith("- ") and (dash is None or depth <= dash):
            dash = depth
            steps.append([])
        if steps:
            steps[-1].append(ln)
    return steps


def unguarded(body: list[str]) -> list[str]:
    """Needed jobs that can end other than `success` with this aggregator still green.

    Understood, one step at a time: `needs.x.result != 'success'` (or one test each for
    failure, cancelled and skipped) in the `if:` of a step that fails, and
    `test "$X" = success` in a script, also through an `env:` copy. `needs.*` stands for
    every job. A result that is only printed is no test, nor is a condition joined with
    `&&` or a step with `continue-on-error`. ponytail: text patterns, not an expression
    evaluator - an aggregator written some other way is reported and a person reads it.
    """
    copies = {}
    for ln in body:
        m = re.match(r"""\s*(\w+)\s*:\s*["']?\$\{\{\s*(needs[^}]*result)\s*\}\}""", ln)
        if m:
            copies[m.group(1)] = m.group(2)
    scripts, conditions = "", ""
    for step in steps_of(body):
        if any(re.search(r"continue-on-error:\s*true", ln) for ln in step):
            continue
        text = ""
        for ln in step:
            for name, expr in copies.items():
                ln = re.sub(rf"\$\{{?{name}\b\}}?|\benv\.{name}\b", expr, ln)
            text += re.sub(r"\b(echo|printf)\b[^;&|]*", "", ln) + "\n"
        scripts += text
        fails = re.search(r"\bexit\s+[1-9]|\bfalse\s*$|setFailed\(", text, re.M)
        when = " ".join(ln for ln in text.splitlines() if re.match(r"\s*(?:-\s*)?if\s*:", ln))
        if fails and "&&" not in when:
            # In a script, a line that joins two tests with `&&` needs both to go wrong.
            conditions += when or "\n".join(ln for ln in text.splitlines() if "&&" not in ln)
            conditions += "\n"

    def guarded(job: str) -> bool:
        names = [
            rf"needs\.{re.escape(job)}",
            rf"""needs\[["']{re.escape(job)}["']\]""",
            r"needs\.\*",
        ]
        ref = rf"(?:{'|'.join(names)})\.result"
        if re.search(rf"""(?:\btest|\[)\s[^|&;\n]*{ref}[^|&;\n]*\s==?\s*["']?success""", scripts):
            return True  # the command itself exits non-zero on anything but success
        if re.search(rf"""{ref}[\s}})"']*!=\s*["']?success""", conditions):
            return True
        seen = re.findall(rf"""{ref}\s*(?:==|,)\s*["'](\w+)["']""", conditions)
        return {"failure", "cancelled", "skipped"} <= set(seen)

    needed = needed_jobs(body)
    return [job for job in needed if not guarded(job)] if needed else ["(needs: not readable)"]


def delegates(body: list[str]) -> bool:
    """The job hands every result to re-actors/alls-green, which fails closed itself."""
    uses = any(re.match(r"\s*-?\s*uses:\s*re-actors/alls-green@", ln) for ln in body)
    return uses and any(re.search(r"jobs:.*toJSON\(needs\)", ln) for ln in body)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument(
        "--require-merge-group",
        action="store_true",
        help="treat missing merge_group as an error (repos using merge queues)",
    )
    args = ap.parse_args()
    root = args.root.resolve()
    wf_dir = root / ".github" / "workflows"
    errors = 0

    def report(level: str, msg: str) -> None:
        nonlocal errors
        if level == "ERROR":
            errors += 1
        print(f"{level}: {msg}")

    files = (
        sorted(list(wf_dir.glob("*.yml")) + list(wf_dir.glob("*.yaml"))) if wf_dir.is_dir() else []
    )
    if not files:
        report("ERROR", f"no workflows found under {wf_dir}")
        print("FAIL: 1 error(s)")
        return 1

    locked = locked_actions(wf_dir)
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        live = "\n".join(re.sub(r"(^|\s)#.*$", "", ln) for ln in text.splitlines())
        rel = f.relative_to(root)
        if not re.search(r"^permissions:", text, re.M):
            report("ERROR", f"{rel}: no top-level permissions block (default token is too broad)")
        if re.search(r"permissions:\s*write-all", text):
            report("ERROR", f"{rel}: permissions: write-all - least privilege, always")
        for i, ln in enumerate(text.splitlines(), 1):
            m = USES_RE.match(ln)
            if not m:
                continue
            action = m.group(1).strip("\"'")
            # `$/` is this repository; the lockfile covers steps, not reusable workflows.
            if action.startswith(("./", "$/", "docker://")):
                continue
            if action.lower() in locked.get(f.name, ()):
                continue
            name = action.split("@")[0]
            official = any(name.startswith(p) for p in OFFICIAL_PREFIXES)
            if not official and not SHA_RE.search(action):
                report("ERROR", f"{rel}:{i}: third-party action not SHA-pinned: {action}")
            elif official and not (SHA_RE.search(action) or MAJOR_TAG_RE.search(action)):
                report(
                    "ERROR",
                    f"{rel}:{i}: official action on a mutable ref: {action} "
                    "(use @vN or a full SHA, never @main)",
                )
        for v in eol_node(live):
            report("ERROR", f"{rel}: Node {v} is an EOL line (verify against nodejs.org)")
        # Only the `on:` declaration: scalar, list or mapping form.
        on = re.search(r"""(?m)^["']?on["']?:(.*(?:\n(?:[ \t-].*|[ \t]*))*)""", live)
        triggers = set(re.findall(r"[a-z_]+", on.group(1))) if on else set()
        if "pull_request" in triggers and "merge_group" not in triggers:
            report(
                "ERROR" if args.require_merge_group else "WARN",
                f"{rel}: pull_request without merge_group - merge queues will stall on this workflow",
            )
        if "timeout-minutes" not in text:
            report("WARN", f"{rel}: no timeout-minutes on any job")
        if "concurrency" not in text:
            report("WARN", f"{rel}: no concurrency group (superseded runs will pile up)")

    all_text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files)
    if "strategy:" in all_text and "if: always()" not in all_text:
        report(
            "WARN",
            "matrix jobs found but no always()-guarded aggregator job - "
            "required checks on individual legs are brittle",
        )
    # Aggregator must fail closed, judged per file (a result test in another
    # workflow proves nothing about this one). `if: always()` with no
    # needs.*.result test at all is the worst case: it is green whatever failed.
    # A test that names only 'failure' passes on cancelled/skipped legs. Accept
    # the != 'success' pattern (covers all) or explicit cancelled+skipped.
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        rel = f.relative_to(root)
        # Judge each job on its own: an aggregator is a job whose OWN keys carry both
        # `needs:` and `if: ...always()`. A step-level `if: always()` (artifact upload)
        # or another job's result test says nothing about it.
        for name, props, body in job_blocks(text):
            props, body = fold(props_with_values(body)), fold(body)
            if not (
                any(re.match(r"\s*needs\s*:", ln) for ln in props)
                and any(re.match(r"\s*if\s*:.*always\(\)", ln) for ln in props)
            ):
                continue
            if delegates(body):
                continue
            missed = unguarded(body)
            if missed:
                report(
                    "ERROR",
                    f"{rel}: job {name!r} stays green when {', '.join(missed)} did not succeed - "
                    "fail the job on needs.<job>.result != 'success' for every job it needs "
                    "(covers failure, cancelled and skipped)",
                )

    print(f"{'FAIL' if errors else 'OK'}: {errors} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
