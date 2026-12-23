#!/usr/bin/env python3
"""Regression cases for the checker scripts the skills ship: setups that once passed and should not.

Usage: python3 scripts/test_checkers.py

Every case is a repository a checker once judged wrong (a green aggregator with an
untested job, `knip || true`, a "strict" setup without typed rules). Stdlib only;
nothing is installed and no network is used.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = "skills/node-ci/scripts/check_workflows.py"
LINT = "skills/node-lint/scripts/check_lint_setup.py"
PROJECT = "skills/node-project-lint/scripts/check_project_lint.py"


def check(script: str, files: dict[str, str], *args: str) -> tuple[int, str]:
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        cmd = [sys.executable, str(ROOT / script), "--root", tmp, *args]
        done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout + done.stderr


def yaml_block(doc: str, marker: str) -> str:
    """The first ```yaml block after `marker` that has a `jobs:` key."""
    text = (ROOT / doc).read_text(encoding="utf-8")
    blocks = re.findall(r"```yaml\n(.*?)```", text[text.index(marker) :], re.S)
    return next(b for b in blocks if "\njobs:" in b)


def jsonc(doc: str, first_line: str) -> str:
    """The fenced block that starts with `first_line`, without its // comment lines."""
    text = (ROOT / doc).read_text(encoding="utf-8")
    block = next(
        b for b in re.findall(r"```jsonc\n(.*?)```", text, re.S) if b.startswith(first_line)
    )
    return "\n".join(ln for ln in block.splitlines() if not ln.lstrip().startswith("//"))


def test_aggregator() -> None:
    good = yaml_block("skills/node-ci/references/ci-playbook.md", "concurrency")
    run = lambda text: check(CI, {".github/workflows/ci.yml": text})  # noqa: E731
    code, out = run(good)
    assert code == 0, out
    test = "needs.test.result != 'success'"
    needs = "needs: [lint, typecheck, test]"
    for name, bad in {
        "untested": good.replace(test, "false"),
        "only failure": good.replace(test, "needs.test.result == 'failure'"),
        "inverted": good.replace(test, "needs.test.result == 'success'"),
        "printed": good.replace("exit 1", "echo failed"),
        "flow list": good.replace(test, "false").replace(
            needs, "needs: [lint,\n      typecheck, test]"
        ),
        "comment on needs": good.replace(test, "false").replace(
            needs, "needs: # required\n      - lint # fast\n      - typecheck\n      - test"
        ),
        "folded if": good.replace(test, "false").replace(
            "    if: always()", "    if: >-\n      always()"
        ),
        "named only": good[: good.index("    steps:\n      - name: Fail if any")]
        + "    steps:\n      - run: echo re-actors/alls-green@v1 # jobs: ${{ toJSON(needs) }}\n",
    }.items():
        assert bad != good, name
        code, out = run(bad)
        assert code == 1 and "stays green when" in out, (name, out)
    block = good.replace(needs, "needs:\n      - lint\n      - typecheck\n      - test")
    assert run(block)[0] == 0, "block-list needs"
    code, out = run(block.replace("needs.typecheck.result != 'success'", "false"))
    assert code == 1 and "typecheck" in out, out
    alls_green = (
        good[: good.index("    steps:\n      - name: Fail if any")]
        + "    steps:\n      - uses: re-actors/alls-green@"
        + "a" * 40
        + "\n        with:\n          jobs: ${{ toJSON(needs) }}\n"
    )
    code, out = run(alls_green)
    assert code == 0, out


def test_strict_lint_needs_the_typed_layer() -> None:
    doc = "skills/node-lint/references/strict-profile.md"
    pkg = {
        "scripts": {"lint": "biome ci --error-on-warnings . && oxlint --type-aware"},
        "devDependencies": {"@biomejs/biome": "2.6.11", "oxlint": "1.99.0", "tsrs": "1.0.0"},
    }
    files = {
        "package.json": json.dumps(pkg),
        "biome.json": jsonc(doc, "// biome.json"),
        ".oxlintrc.json": jsonc(doc, "// .oxlintrc.json"),
    }
    code, out = check(LINT, files, "--strict")
    assert code == 0 and "WARN" not in out, out
    for limit, looser in (('"maxLines": 400', '"maxLines": 800'), ('"max": 3', '"max": 9')):
        loose = files["biome.json"].replace(limit, looser)
        code, out = check(LINT, {**files, "biome.json": loose}, "--strict")
        assert loose != files["biome.json"] and code == 1 and "is looser" in out, out
    del files[".oxlintrc.json"]
    code, out = check(LINT, files, "--strict")
    assert code == 1 and "no-unsafe-assignment is not enforced" in out, out
    # Typed rules that `lint` never runs are not enforced either.
    files[".oxlintrc.json"] = jsonc(doc, "// .oxlintrc.json").replace(
        '"plugins"', '"options": { "typeAware": true }, "plugins"'
    )
    assert check(LINT, files, "--strict")[0] == 0, "type-aware by config"
    pkg["scripts"]["lint"] = "biome ci --error-on-warnings ."
    files["package.json"] = json.dumps(pkg)
    assert check(LINT, files, "--strict")[0] == 1
    files["eslint.config.js"] = "export default [tseslint.configs.strictTypeChecked];\n"
    assert check(LINT, files, "--strict")[0] == 1, "an ESLint config that lint never runs"
    del files["eslint.config.js"]
    pkg["scripts"] = {
        "lint": "biome ci --error-on-warnings . && npm run lint:types",
        "lint:types": "oxlint --type-aware",
    }
    files["package.json"] = json.dumps(pkg)
    assert check(LINT, files, "--strict")[0] == 0, "through an alias"
    pkg["scripts"]["lint:types"] += " || true"
    files["package.json"] = json.dumps(pkg)
    assert check(LINT, files, "--strict")[0] == 1, "masked"
    eslint = "export default [tseslint.configs.disableTypeChecked];\n"
    pkg = {"scripts": {"lint": "eslint . --max-warnings=0"}}
    files = {"package.json": json.dumps(pkg), "eslint.config.js": eslint}
    code, out = check(LINT, files, "--strict")
    assert code == 1 and "no-unsafe-assignment is not enforced" in out, out


def test_project_gate_can_fail() -> None:
    def knip(script: str, alias: str = "") -> int:
        scripts = {"lint:project": script} | ({"knip": alias} if alias else {})
        pkg = {"scripts": scripts, "devDependencies": {"knip": "6.57.0"}}
        files = {"package.json": json.dumps(pkg), "knip.json": '{"entry": ["src/a.ts!"]}'}
        return check(PROJECT, files)[0]

    good = ("knip", "npx knip && echo ok", "npm exec -- knip", "eslint --fix && CI=1 knip")
    for script in (*good, "knip || exit 1"):
        assert knip(script) == 0, script
    masked = ("knip || true", "knip; true", "knip | cat", "knip && knip --strict || true")
    for script in (*masked, "echo knip", "knip --no-exit-code"):
        assert knip(script) == 1, script
    assert knip("npm run knip", alias="knip") == 0
    for call in ("npm run knip", "pnpm knip"):
        assert knip(call, alias="knip --no-exit-code") == 1, call
    assert knip("eslint .", alias="knip") == 1, "lint:project never reaches it"
    pkg = {"scripts": {"x": "echo depcruise"}, "devDependencies": {"dependency-cruiser": "18.9.1"}}
    assert check(PROJECT, {"package.json": json.dumps(pkg)})[0] == 1


def test_merge_group_trigger() -> None:
    body = "permissions: {}\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: x\n"
    stalls = (
        "on: pull_request\n",
        "on: [pull_request]\n",
        "on:\n  pull_request:\n  # merge_group:\n",
    )
    fine = (
        "on: [pull_request, merge_group]\n",
        "on:\n  pull_request:\n  merge_group:\n",
        "on: push\n",
    )
    for want, triggers in ((1, stalls), (0, fine)):
        for on in triggers:
            files = {".github/workflows/w.yml": on + body}
            assert check(CI, files, "--require-merge-group")[0] == want, on


def test_ci_recipes_pass_their_own_checker() -> None:
    """Every complete workflow the skills print, as printed."""
    seen = 0
    for doc in sorted((ROOT / "skills").rglob("*.md")):
        for block in re.findall(r"```ya?ml\n(.*?)```", doc.read_text(encoding="utf-8"), re.S):
            if re.search(r"^on:", block, re.M) and re.search(r"^jobs:", block, re.M):
                seen += 1
                code, out = check(CI, {".github/workflows/w.yml": block})
                assert code == 0, (doc.name, out)
    assert seen >= 2, seen


def test_documented_boundaries_are_seen() -> None:
    """Each recipe alone is a project check: its globs must not read as comments."""
    text = (ROOT / "skills/node-project-lint/references/project-lint-playbook.md").read_text(
        encoding="utf-8"
    )
    section = text[text.index("## 3. ") : text.index("## 4. ")]
    names = {"jsonc": "biome.json", "js": "eslint.config.js"}
    blocks = re.findall(r"```(jsonc|js)\n(.*?)```", section, re.S)
    assert {kind for kind, _ in blocks} == set(names)
    for kind, block in blocks:
        code, out = check(PROJECT, {"package.json": "{}", names[kind]: block})
        assert code == 0, (kind, out)


def main() -> int:
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    for name, test in tests:
        test()
        print(f"ok  {name}")
    print(f"OK: {len(tests)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
