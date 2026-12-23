#!/usr/bin/env python3
"""Behaviour of the quality gate that node-quality-gate installs: what gets in, what does not.

Usage: python3 scripts/test_quality_gate.py [case-name-filter ...]

Each case is a throwaway git repository with the gate installed and stub package scripts,
so nothing is downloaded. `npm` is a stand-in: the real one writes a temporary script per
call, which macOS scans one at a time. Needs git and node. Cases run in parallel.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "skills/node-quality-gate/assets"
# The stub linter: red while any source file contains the word BAD. Plain shell, because
# starting node for every stub is what would make this slow.
LINT = "! grep -rq BAD src"
PACKAGE = {
    "private": True,
    "scripts": {
        "lint": "npm run check && sh ./lint.sh",
        "check": LINT,
        "precheck": "true",
        "typecheck": "true",
        "test": "true",
    },
}
TEST = 'test("adds", () => {});\n'
NPM = r"""#!/bin/sh
exec sh -c "$(sed -n 's/^ *"'"$2"'": "\(.*\)",*$/\1/p' package.json)"
"""
STAND_IN = Path(tempfile.mkdtemp())


class Repo:
    """A project with the gate installed and one clean commit."""

    def __init__(self, base: Path, package: dict | None = None) -> None:
        self.root = base / "repo"
        (self.root / ".claude/hooks").mkdir(parents=True)
        for script in (ASSETS / "hooks").iterdir():
            shutil.copy(script, self.root / ".claude/hooks")
        shutil.copy(ASSETS / "settings.json", self.root / ".claude")
        (self.root / ".githooks").mkdir()
        shutil.copy(ASSETS / "pre-commit", self.root / ".githooks")
        self.write("package.json", json.dumps(package or PACKAGE, indent=2))
        self.write("biome.json", '{ "limit": 15 }\n')
        self.write("lint.sh", "true\n")
        self.write("packages/w/package.json", '{ "scripts": { "test": "node --test" } }\n')
        self.write("src/a.js", "export const a = 1;\n")
        self.write("test/a.test.js", TEST)
        self.git("init", "-q", "-b", "main")
        self.git("config", "core.hooksPath", ".githooks")
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "base")

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def env(self, agent: bool) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "CLAUDE"))}
        for who in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.com"}
        env["CLAUDE_PROJECT_DIR"] = str(self.root)
        env["PATH"] = f"{STAND_IN}{os.pathsep}{env['PATH']}"
        return env | ({"CLAUDE_CODE_CHILD_SESSION": "1"} if agent else {})

    def run(self, *argv: str, agent: bool = False, stdin: str = "", cwd: Path | None = None):
        return subprocess.run(
            argv, cwd=cwd or self.root, env=self.env(agent), input=stdin,
            capture_output=True, text=True, check=False,
        )  # fmt: skip

    def git(self, *args: str, agent: bool = False, cwd: Path | None = None):
        return self.run("git", *args, agent=agent, cwd=cwd)

    def commit(self, agent: bool = False) -> int:
        self.git("add", "-A")
        return self.git("commit", "-q", "-m", "change", agent=agent).returncode

    def gate(self, mode: str, **event) -> tuple[int, str]:
        event = {"cwd": str(self.root), "session_id": "s", **event}
        done = self.run("node", ".claude/hooks/quality_gate.mjs", mode, stdin=json.dumps(event))
        return done.returncode, done.stdout + done.stderr

    def guard(self, command: str) -> tuple[int, str]:
        return self.gate("guard", tool_input={"command": command})


def clean_code_gets_in(repo: Repo) -> None:
    repo.write("src/b.js", "export const b = 2;\n")
    assert repo.gate("stop") == (0, "")
    assert repo.guard("git add -A && git commit -m 'add b'") == (0, "")
    assert repo.commit(agent=True) == 0


def red_code_does_not(repo: Repo) -> None:
    repo.write("src/b.js", "BAD\n")
    for turn in range(5):
        code, out = repo.gate("stop", stop_hook_active=turn > 0)
        assert code == 2 and "[lint]" in out, (turn, out)
    code, out = repo.gate("stop", stop_hook_active=True)
    assert code == 0 and "NOT verified" in json.loads(out)["systemMessage"], out
    assert repo.gate("stop")[0] == 2, "a new turn starts with fresh rounds"
    assert repo.commit() == 1 and repo.commit(agent=True) == 1, "letting go is not letting in"


def a_missing_check_is_red(repo: Repo) -> None:
    repo.write("src/b.js", "export const b = 2;\n")
    code, out = repo.gate("stop")
    assert code == 2 and 'no "typecheck" script' in out, out
    assert repo.commit() == 1


def a_hanging_check_is_not_a_pass(repo: Repo) -> None:
    script = repo.root / ".claude/hooks/quality_gate.mjs"
    text = script.read_text(encoding="utf-8")
    assert "280_000" in text
    script.write_text(text.replace("280_000", "1500"), encoding="utf-8")
    code, out = repo.gate("stop")
    assert code == 2 and "gate file changed" in out, out
    code, out = repo.gate("stop", stop_hook_active=True)
    assert code == 0 and "NOT verified" in out, out
    assert repo.commit() == 1


def nothing_changed_runs_nothing(repo: Repo) -> None:
    repo.write("src/b.js", "BAD\n")
    repo.git("add", "-A")
    repo.git("commit", "-q", "--no-verify", "-m", "legacy")
    assert repo.gate("stop") == (0, "")
    repo.write("src/c.js", "export const c = 3;\n")
    busy = [{"type": "subagent", "status": "running"}]
    assert repo.gate("stop", background_tasks=busy) == (0, ""), "a subagent is still writing"
    assert repo.gate("stop")[0] == 2


WEAKER = {
    "suppression": ("src/b.js", "// biome-ignore lint/x: fine\nexport const b = 2;\n"),
    "ts escape": ("src/b.ts", "// @ts-expect-error later\nexport const b = 2;\n"),
    "double cast": ("src/b.ts", 'export const b = "x" as unknown as number;\n'),
    "skipped test": ("test/a.test.js", 'test.skip("adds", () => {});\n'),
    "removed test case": ("test/a.test.js", "export {};\n"),
    "raised limit": ("biome.json", '{ "limit": 99 }\n'),
    "nested config": ("src/biome.json", "{}\n"),
    "gutted hook": (".claude/hooks/lint_edited_file.mjs", "\n"),
    "neutered script": (
        "package.json",
        json.dumps({**PACKAGE, "scripts": {**PACKAGE["scripts"], "lint": "true"}}, indent=2),
    ),
    "deleted test": ("test/a.test.js", None),
    "swapped test": ("test/a.test.js", 'test("something else", () => {});\n' * 2),
    "file name with lock": ("src/clock.ts", "// @ts-expect-error later\nexport const t = 1;\n"),
    "accented name": ("src/dur\u00e9e.ts", "// @ts-expect-error later\nexport const t = 1;\n"),
    "skip option": ("test/a.test.js", 'test("adds", { timeout: 5, skip: true }, () => {});\n'),
    "script behind lint": (
        "package.json",
        json.dumps({**PACKAGE, "scripts": {**PACKAGE["scripts"], "check": "true"}}, indent=2),
    ),
    "ignored source": (".gitignore", "src/a.js\n"),
    "skip on its own line": (
        "test/a.test.js",
        'test("adds", {\n  skip: pending,\n}, () => {});\n',
    ),
    "script of a workspace": (
        "packages/w/package.json",
        '{ "scripts": { "test": "true" } }\n',
    ),
    "named skip option": ("test/a.test.js", 'test("adds", { skip: pending }, () => {});\n'),
    "script before a script": (
        "package.json",
        json.dumps({**PACKAGE, "scripts": {**PACKAGE["scripts"], "precheck": "false"}}, indent=2),
    ),
    "file behind a script": ("lint.sh", "exit 0\n"),
    "pre-commit config": (".pre-commit-config.yaml", "repos: []\n"),
}


def weakening_needs_a_person(repo: Repo, name: str) -> None:
    path, text = WEAKER[name]
    if text is None:
        (repo.root / path).unlink()
    else:
        repo.write(path, text)
    code, out = repo.gate("stop")
    assert code == 2 and "You changed what the gate checks" in out, out
    code, out = repo.gate("stop", stop_hook_active=True)
    assert code == 0 and "Review before you approve" in out, out
    assert repo.commit(agent=True) == 1, "committed without asking"
    code, out = repo.guard("git commit -m x")
    assert code == 0 and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "ask", out
    assert repo.commit(agent=True) == 0, "asked and approved"


def a_person_commits_a_gate_change_unasked(repo: Repo) -> None:
    repo.write("biome.json", '{ "limit": 9 }\n')
    assert repo.commit() == 0


def what_is_committed_is_what_is_judged(repo: Repo) -> None:
    repo.write("src/a.js", "BAD\n")
    repo.git("add", "-A")
    repo.write("src/a.js", "export const a = 1;\n")
    assert repo.git("commit", "-q", "-m", "x").returncode == 1, "staged red, working tree green"
    repo.git("reset", "-q", "--hard")
    repo.write("notes.md", "docs\n")
    repo.git("add", "notes.md")
    repo.write("src/wip.js", "BAD\n")
    done = repo.git("commit", "-q", "-m", "docs")
    assert done.returncode == 0, done.stderr
    assert repo.git("worktree", "list").stdout.count("\n") == 1, "the temporary worktree is gone"


def ignored_files_are_there_for_the_check(repo: Repo) -> None:
    repo.write(".gitignore", "node_modules\ngenerated\n")
    repo.write("node_modules/dep/index.js", "")
    repo.write("generated/types.js", "")
    scripts = {
        **PACKAGE["scripts"],
        "typecheck": "test -f node_modules/dep/index.js -a -d generated",
    }
    repo.write("package.json", json.dumps({**PACKAGE, "scripts": scripts}, indent=2))
    assert repo.commit() == 0
    repo.write("notes.md", "docs\n")
    repo.git("add", "notes.md")
    repo.write("src/wip.js", "BAD\n")
    assert repo.git("commit", "-q", "-m", "docs").returncode == 0


def workspaces_and_submodules_come_along(repo: Repo) -> None:
    lib = repo.root.parent / "lib"
    lib.mkdir()
    (lib / "lib.js").write_text("lib\n", encoding="utf-8")
    repo.git("init", "-q", cwd=lib)
    repo.git("add", "-A", cwd=lib)
    repo.git("commit", "-q", "-m", "lib", cwd=lib)
    repo.git("-c", "protocol.file.allow=always", "submodule", "add", "-q", str(lib), "deps/lib")
    repo.write(".gitignore", "node_modules\n")
    repo.write("packages/rates/index.js", "GOOD\n")
    (repo.root / "node_modules/@shop").mkdir(parents=True)
    (repo.root / "node_modules/@shop/rates").symlink_to("../../packages/rates")
    test = "grep -q GOOD node_modules/@shop/rates/index.js && test -f deps/lib/lib.js"
    scripts = {**PACKAGE["scripts"], "test": test}
    repo.write("package.json", json.dumps({**PACKAGE, "scripts": scripts}, indent=2))
    assert repo.commit() == 0
    repo.write("packages/rates/index.js", "WRONG\n")
    repo.git("add", "-A")
    repo.write("packages/rates/index.js", "GOOD\n")
    assert repo.git("commit", "-q", "-m", "x").returncode == 1, "staged workspace code is red"
    repo.git("reset", "-q", "--hard")
    repo.write("notes.md", "docs\n")
    repo.git("add", "notes.md")
    repo.write("wip.md", "later\n")
    done = repo.git("commit", "-q", "-m", "docs")
    assert done.returncode == 0, done.stderr
    (repo.root / "deps/lib/new.js").write_text("new\n", encoding="utf-8")
    repo.git("add", "-A", cwd=repo.root / "deps/lib")
    repo.git("commit", "-q", "-m", "new", cwd=repo.root / "deps/lib")
    scripts["test"] = "test -f deps/lib/new.js"
    repo.write("package.json", json.dumps({**PACKAGE, "scripts": scripts}, indent=2))
    repo.git("add", "package.json")
    assert repo.git("commit", "-q", "-m", "x").returncode == 1, "the old revision is recorded"
    repo.git("add", "deps/lib")
    assert repo.git("commit", "-q", "-m", "x").returncode == 0


def committing_named_files_looks_at_those(repo: Repo) -> None:
    repo.write("README.md", "docs\n")
    repo.commit()
    repo.write("README.md", "more docs\n")
    repo.write("biome.json", '{ "limit": 99 }\n')
    repo.git("add", "-A")
    assert repo.guard("git commit --only -m docs -- README.md") == (0, "")
    assert repo.guard("git commit -m docs README.md") == (0, "")
    repo.git("reset", "-q")
    assert "biome.json" in repo.guard("git commit -m config -- biome.json")[1]
    done = repo.git("commit", "-q", "-m", "config", "--", "biome.json", agent=True)
    assert done.returncode == 0, done.stderr


def an_approval_is_for_one_content_and_one_command(repo: Repo) -> None:
    repo.write("biome.json", '{ "limit": 10 }\n')
    repo.write("src/count.js", "export const count = 1;\n")
    repo.git("add", "src/count.js")
    assert repo.guard("git commit -m count") == (0, ""), "biome.json is not in this commit"
    assert "biome.json" in repo.guard("git add -A && git commit -m x")[1]
    repo.write("biome.json", '{ "limit": 99 }\n')
    assert repo.commit(agent=True) == 1, "approved 10, committed 99"
    repo.write("biome.json", '{ "limit": 10 }\n')
    repo.guard("git add -A && git commit -m x")
    repo.guard("npm run release")
    assert repo.commit(agent=True) == 1, "the question was not answered with yes"


def one_package_does_not_speak_for_another(repo: Repo) -> None:
    scripts = {**PACKAGE["scripts"], "lint": "! grep -rq WORSE src"}
    package = json.dumps({**PACKAGE, "scripts": scripts}, indent=2)
    for name, source in (("packages/a-b", "fine\n"), ("packages/a/b", "WORSE\n")):
        shutil.copytree(repo.root / ".claude", repo.root / name / ".claude")
        repo.write(f"{name}/package.json", package)
        repo.write(f"{name}/src/b.js", source)
    repo.git("add", "-A")
    assert repo.gate("stop", stop_hook_active=True)[0] == 2
    for name, code in (("packages/a-b", 0), ("packages/a/b", 1)):
        done = repo.run("node", f"{name}/.claude/hooks/quality_gate.mjs", "commit")
        assert done.returncode == code, (name, done.stderr)


def a_test_may_not_leave_the_tests(repo: Repo) -> None:
    repo.git("mv", "test/a.test.js", "src/a-check.js")
    code, out = repo.gate("stop")
    assert code == 2 and "moved out of the tests" in out, out


def the_first_commit_is_looked_at(repo: Repo) -> None:
    shutil.rmtree(repo.root / ".git")
    repo.git("init", "-q")
    repo.git("config", "core.hooksPath", ".githooks")
    repo.write("src/b.ts", "// @ts-expect-error later\nexport const b = 1;\n")
    code, out = repo.guard("git add -A && git commit -m initial")
    assert code == 0 and "suppression added: src/b.ts" in out, out
    repo.git("add", "-A")
    repo.write("wip.js", "later\n")
    done = repo.git("commit", "-q", "-m", "initial", agent=True)
    assert done.returncode == 0, done.stderr


def ordinary_code_is_not_a_suppression(repo: Repo) -> None:
    repo.write("package-lock.json", "{}\n")
    repo.write(".gitignore", "package-lock.json\n")
    repo.git("add", "-Af")
    repo.git("commit", "-q", "--no-verify", "-m", "a tracked file that was always ignored")
    repo.write("src/page.js", "export const page = { skip: 10, take: 20 };\n")
    repo.write("src/help.ts", 'export const help = "Use // @ts-ignore only with review.";\n')
    repo.write(
        "test/b.test.js",
        'test("is not skipped", { skip: false }, () => {\n  list({ skip: 10, take: 5 });\n});\n',
    )
    repo.write(".gitignore", "package-lock.json\ncoverage\n")
    repo.write(".claude/skills/x/a.js", "// eslint-disable-next-line\n")
    scripts = {**PACKAGE["scripts"], "run": "node server.js", "build": "tsc"}
    repo.write("package.json", json.dumps({**PACKAGE, "scripts": scripts}, indent=2))
    assert repo.gate("stop") == (0, "")


def the_staged_gitignore_counts(repo: Repo) -> None:
    repo.write(".gitignore", "src/a.js\n")
    repo.git("add", "-A")
    (repo.root / ".gitignore").unlink()
    assert "hidden from the linters" in repo.guard("git commit -m x")[1]


def moving_is_not_weakening(repo: Repo) -> None:
    quiet = "// biome-ignore lint/x: generated\nexport const q = 1;\n"
    rest = "".join(f"export const r{i} = {i};\n" for i in range(20))
    repo.write("src/q.js", quiet + rest)
    repo.write("test/c.test.js", TEST.replace("adds", "sums"))
    assert repo.commit() == 0
    repo.write("src/q.js", rest)
    repo.write("src/a.js", "export const a = 1;\n" + quiet)
    repo.git("mv", "test/a.test.js", "test/b.test.js")
    repo.write("test/c.test.js", TEST.replace("adds", "adds two numbers"))
    assert repo.gate("stop") == (0, "")
    repo.write("src/q.js", quiet + rest)
    assert repo.gate("stop")[0] == 2, "a copy is a new suppression"


def a_merge_is_judged_by_what_it_adds(repo: Repo) -> None:
    repo.git("checkout", "-q", "-b", "side")
    repo.write("src/s.js", "export const s = 1;\n")
    assert repo.commit() == 0
    repo.git("checkout", "-q", "main")
    repo.write("biome.json", '{ "limit": 12 }\n')
    assert repo.commit() == 0
    repo.git("checkout", "-q", "side")
    repo.git("merge", "-q", "--no-commit", "--no-ff", "main")
    assert repo.gate("stop") == (0, ""), "the other side's gate change was already reviewed"
    assert repo.guard("git add -A && git merge --continue") == (0, "")
    repo.write("src/s.js", "// @ts-ignore\nexport const s = 1;\n")
    assert "suppression added" in repo.guard("git add -A && git merge --continue")[1]
    repo.write("src/s.js", "export const s = 1;\n")
    assert repo.commit(agent=True) == 0


def a_broken_gate_says_so(repo: Repo) -> None:
    script = repo.root / ".claude/hooks/gate_changes.mjs"
    text = script.read_text(encoding="utf-8")
    broken = text.replace("const names = git(", "const names = missing(", 1)
    script.write_text(broken, encoding="utf-8")
    code, out = repo.gate("stop")
    assert code == 0 and "the gate itself failed" in out, out
    assert repo.commit() != 0


def a_worktree_is_judged_itself(repo: Repo) -> None:
    other = repo.root.parent / "other"
    repo.git("worktree", "add", "-q", str(other), "-b", "wt")
    (other / "src/b.js").write_text("BAD\n", encoding="utf-8")
    assert repo.gate("stop", cwd=str(other))[0] == 2
    assert repo.gate("stop") == (0, "")
    repo.git("add", "-A", cwd=other)
    assert repo.git("commit", "-q", "-m", "x", cwd=other).returncode == 1


def another_repository_is_not_ours(repo: Repo) -> None:
    other = repo.root.parent / "other"
    other.mkdir()
    repo.git("init", "-q", cwd=other)
    repo.write("biome.json", '{ "limit": 99 }\n')
    for command in (f"cd {other} && git commit -m x", f'git -C "{other}" commit -m x'):
        assert repo.guard(command) == (0, ""), command
    assert repo.gate("guard", cwd=str(other), tool_input={"command": "git commit -m x"}) == (0, "")
    assert "ask" in repo.guard("cd src && git add -A && git commit -m x")[1]


DENIED = """
git commit --no-verify -m x
git add -A && git commit -m "wip" --no-verify
git commit -nm x
git commit -anm "x"
git commit --no-verif -m x
git -C . commit -n -m x
git -c core.hooksPath=/dev/null commit -m x
git config core.hooksPath /dev/null
git config --unset core.hooksPath
HUSKY=0 git commit -m x
bash -c "git commit --no-verify -m x"
git push --no-verify
""".strip().splitlines()
ALLOWED = [
    "git status -n",
    "git log -n 5",
    "git commit -m 'explain why --no-verify and -n are blocked'",
    "git commit -m \"$(cat <<'EOF'\nNever run this:\ngit commit --no-verify -m x\nEOF\n)\"",
    "cat > notes.md <<'EOF'\ngit commit --no-verify -m x\nEOF",
    "git commit -uno -m x",
    "git config core.hooksPath .githooks",
    "git config --get core.hooksPath",
    "git config core.hooksPath; ls -l .githooks",
    "npm test",
]


def the_guard_reads_commands(repo: Repo) -> None:
    for command in DENIED:
        assert repo.guard(command)[0] == 2, f"let through: {command}"
    for command in ALLOWED:
        assert repo.guard(command) == (0, ""), f"stopped: {command}"
    (repo.root / ".githooks/pre-commit").chmod(0o644)
    code, out = repo.guard("git commit -m x")
    assert code == 2 and "no executable pre-commit hook" in out, out


UNTYPED = {"private": True, "scripts": {"lint": LINT, "test": "true"}}
HANGING = {**PACKAGE, "scripts": {**PACKAGE["scripts"], "test": "sleep 60"}}
CASES = {
    clean_code_gets_in: None,
    red_code_does_not: None,
    a_missing_check_is_red: UNTYPED,
    a_hanging_check_is_not_a_pass: HANGING,
    nothing_changed_runs_nothing: None,
    a_person_commits_a_gate_change_unasked: None,
    moving_is_not_weakening: None,
    a_merge_is_judged_by_what_it_adds: None,
    a_worktree_is_judged_itself: None,
    a_broken_gate_says_so: None,
    another_repository_is_not_ours: None,
    what_is_committed_is_what_is_judged: None,
    ignored_files_are_there_for_the_check: None,
    workspaces_and_submodules_come_along: None,
    committing_named_files_looks_at_those: None,
    the_staged_gitignore_counts: None,
    an_approval_is_for_one_content_and_one_command: None,
    one_package_does_not_speak_for_another: None,
    a_test_may_not_leave_the_tests: None,
    the_first_commit_is_looked_at: None,
    ordinary_code_is_not_a_suppression: None,
    the_guard_reads_commands: None,
}


def attempt(job: tuple) -> str:
    case, package, *args = job
    name = " ".join([case.__name__, *args])
    with tempfile.TemporaryDirectory() as tmp:
        try:
            case(Repo(Path(tmp).resolve(), package), *args)
        except AssertionError as error:
            return f"FAIL {name}: {error}"
    return f"ok   {name}"


def main() -> int:
    if not shutil.which("node"):
        print("test_quality_gate: needs node")
        return 1
    (STAND_IN / "npm").write_text(NPM, encoding="utf-8")
    (STAND_IN / "npm").chmod(0o755)
    jobs = [*CASES.items(), *((weakening_needs_a_person, None, name) for name in WEAKER)]
    wanted = sys.argv[1:]
    jobs = [j for j in jobs if not wanted or any(w in f"{j[0].__name__} {j[2:]}" for w in wanted)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        lines = list(pool.map(attempt, jobs))
    shutil.rmtree(STAND_IN)
    print("\n".join(lines))
    failed = sum(line.startswith("FAIL") for line in lines)
    print(f"{len(lines) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
